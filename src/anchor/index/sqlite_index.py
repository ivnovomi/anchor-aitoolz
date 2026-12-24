"""Índice SQLite: `.anchor/cache/index.sqlite`.

Tablas:
- `files`: cada archivo de registro con el hash de su contenido. Es lo que
  permite saber qué ha cambiado sin volver a leer todo.
- `records`: los campos de los registros válidos, uno por archivo.
- `records_fts`: búsqueda de texto completo (FTS5) sobre título, cuerpo,
  categoría y ámbito, sin distinguir mayúsculas ni tildes.
- `edges`: enlaces entre registros (`supersedes`, `superseded_by`, `links`),
  la base de las consultas de grafo que vendrán después.

Si el archivo falta, está corrupto o es de otra versión del esquema, se
reconstruye: es una caché, nunca contiene nada que no esté en los archivos.

Varios procesos lo usan a la vez (el servidor MCP, el CLI, los hooks). Por
eso `sync` toma el bloqueo de escritura (`BEGIN IMMEDIATE`) antes de leer qué
hay indexado, un índice nuevo se crea en un archivo temporal y se pone en su
sitio de una vez, y "la base de datos está bloqueada" se espera
(`busy_timeout`) o se propaga, pero nunca se confunde con un índice roto.
"""

import json
import os
import re
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from anchor.domain.record import Record, Status
from anchor.store.event_log import content_hash
from anchor.store.files import retry_on_permission_error
from anchor.store.project import anchor_dir
from anchor.store.record_store import RecordStore, read_record_text
from anchor.store.records import RecordFormatError, parse_record

INDEX_SCHEMA_VERSION = 1

# Estados que una búsqueda devuelve por defecto: lo que está vivo.
LIVE_STATUSES = (Status.PROPOSED, Status.ACTIVE)

_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE files (
    path TEXT PRIMARY KEY,          -- relativa a la raíz del proyecto, con '/'
    hash TEXT NOT NULL,
    valid INTEGER NOT NULL
);
CREATE TABLE records (
    path TEXT PRIMARY KEY REFERENCES files(path) ON DELETE CASCADE,
    id TEXT NOT NULL,
    type TEXT NOT NULL,
    family TEXT NOT NULL,
    status TEXT NOT NULL,
    title TEXT NOT NULL,
    category TEXT,
    importance INTEGER NOT NULL,
    scope TEXT NOT NULL,            -- JSON
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE INDEX records_id ON records(id);
CREATE INDEX records_status ON records(status);
CREATE TABLE edges (
    path TEXT NOT NULL REFERENCES files(path) ON DELETE CASCADE,
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    kind TEXT NOT NULL
);
CREATE INDEX edges_source ON edges(source);
CREATE INDEX edges_target ON edges(target);
CREATE VIRTUAL TABLE records_fts USING fts5(
    path UNINDEXED, title, body, category, scope,
    tokenize = 'unicode61 remove_diacritics 2'
);
"""

# Pesos de bm25 por columna (path, title, body, category, scope):
# una coincidencia en el título vale mucho más que una en el cuerpo.
_BM25_WEIGHTS = "0.0, 10.0, 1.0, 3.0, 2.0"


@dataclass(frozen=True)
class SyncReport:
    added: int = 0
    updated: int = 0
    removed: int = 0
    unchanged: int = 0
    invalid: int = 0
    rebuilt: bool = False

    @property
    def changed(self) -> int:
        return self.added + self.updated + self.removed


@dataclass(frozen=True)
class IndexStatus:
    """Diferencia entre el índice y los archivos, sin modificar nada."""

    exists: bool
    new: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)

    @property
    def fresh(self) -> bool:
        return self.exists and not (self.new or self.modified or self.deleted)


@dataclass(frozen=True)
class Hit:
    id: str
    path: str
    type: str
    status: str
    title: str
    importance: int
    snippet: str
    score: float


@dataclass(frozen=True)
class SearchResult:
    hits: list[Hit]
    all_words: bool  # False: ningún registro tenía todas las palabras; son los que tienen alguna


class RecordIndex:
    # Segundos que se espera a que otro proceso suelte el índice.
    busy_timeout: float = 10.0

    def __init__(self, root: Path) -> None:
        self.root = root
        self.path = anchor_dir(root) / "cache" / "index.sqlite"
        self.store = RecordStore(root)

    # --- Sincronización -------------------------------------------------------

    def sync(self) -> SyncReport:
        """Pone el índice al día con los archivos: solo toca lo que cambió."""
        return self._sync(full=False)

    def _sync(self, *, full: bool) -> SyncReport:
        rebuilt = self._ensure_schema()
        with self._connect() as db:
            # El bloqueo de escritura va antes de leer lo indexado: si no, dos
            # procesos ven el mismo archivo sin indexar y los dos lo insertan.
            db.execute("BEGIN IMMEDIATE")
            if full:
                db.execute("DELETE FROM records_fts")
                db.execute("DELETE FROM files")  # records y edges en cascada
            indexed = dict(db.execute("SELECT path, hash FROM files").fetchall())
            current = self._current_hashes()
            added = updated = unchanged = invalid = 0
            for rel, (path, digest, content) in current.items():
                if indexed.get(rel) == digest:
                    unchanged += 1
                    continue
                if rel in indexed:
                    updated += 1
                else:
                    added += 1
                self._delete(db, rel)  # idempotente: por si quedaron filas sueltas
                if not self._insert(db, rel, digest, content):
                    invalid += 1
            removed = 0
            for rel in indexed.keys() - current.keys():
                self._delete(db, rel)
                removed += 1
        return SyncReport(added, updated, removed, unchanged, invalid, rebuilt)

    def rebuild(self) -> SyncReport:
        """Vacía el índice y lo vuelve a llenar desde los archivos (`anchor index rebuild`).

        Todo pasa en una sola transacción con el bloqueo de escritura: quien
        busca a la vez ve el índice de antes o el nuevo, nunca uno a medias, y
        no hace falta sustituir el archivo (en Windows falla si otro proceso lo
        tiene abierto). Un índice roto o de otra versión se recrea antes. El
        número de archivos es el que quedó indexado en esa transacción."""
        report = self._sync(full=True)
        return SyncReport(report.added, 0, 0, 0, report.invalid, rebuilt=True)

    def status(self) -> IndexStatus:
        if not self._schema_ok():
            return IndexStatus(exists=False)
        current = {rel: digest for rel, (_, digest, _) in self._current_hashes().items()}
        with self._connect() as db:
            indexed = dict(db.execute("SELECT path, hash FROM files").fetchall())
        return IndexStatus(
            exists=True,
            new=sorted(current.keys() - indexed.keys()),
            modified=sorted(rel for rel in current.keys() & indexed.keys() if current[rel] != indexed[rel]),
            deleted=sorted(indexed.keys() - current.keys()),
        )

    # --- Consultas ------------------------------------------------------------

    def search(
        self,
        text: str,
        *,
        statuses: tuple[str, ...] | None = tuple(LIVE_STATUSES),
        record_type: str | None = None,
        limit: int = 10,
    ) -> SearchResult:
        """Busca registros por texto; la última palabra admite prefijo
        ("canon" encuentra "canónica").

        Primero exige todas las palabras. Si ningún registro las tiene todas
        (típico de una pregunta en lenguaje natural), devuelve los que tienen
        alguna, ordenados por relevancia: bm25 da poco peso a las palabras
        frecuentes como "los" o "cómo".
        """
        for any_word in (False, True):
            match = to_fts_query(text, any_word=any_word)
            if match is None:
                return SearchResult([], all_words=True)
            hits = self._search(match, statuses, record_type, limit)
            if hits:
                return SearchResult(hits, all_words=not any_word)
        return SearchResult([], all_words=True)

    def _search(
        self, match: str, statuses: tuple[str, ...] | None, record_type: str | None, limit: int
    ) -> list[Hit]:
        sql = f"""
            SELECT r.id, r.path, r.type, r.status, r.title, r.importance,
                   snippet(records_fts, 2, '[', ']', ' … ', 12),
                   bm25(records_fts, {_BM25_WEIGHTS}) AS score
            FROM records_fts JOIN records r ON r.path = records_fts.path
            WHERE records_fts MATCH ?
        """
        params: list[object] = [match]
        if statuses:
            sql += f" AND r.status IN ({', '.join('?' * len(statuses))})"
            params.extend(statuses)
        if record_type:
            sql += " AND (r.type = ? OR r.family = ?)"
            params.extend([record_type, record_type])
        sql += " ORDER BY score, r.importance DESC, r.id LIMIT ?"
        params.append(limit)
        with self._connect() as db:
            return [Hit(*row) for row in db.execute(sql, params)]

    def neighbours(self, record_id: str) -> list[tuple[str, str, str]]:
        """Enlaces que salen o llegan a un registro: `(origen, tipo, destino)`."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT source, kind, target FROM edges WHERE source = ? OR target = ? ORDER BY source, kind, target",
                (record_id, record_id),
            )
            return [tuple(row) for row in rows]

    # --- Internos -------------------------------------------------------------

    def _current_hashes(self) -> dict[str, tuple[Path, str, Record | str | None]]:
        """`ruta relativa → (ruta, hash, contenido)`.

        Lo que está en la caché de registros (`load_cached`) llega ya leído y
        validado, con el hash de su texto. El resto se lee y se resume aquí,
        pero no se analiza: solo `_insert` lo analiza, y solo si su hash no es
        el del índice. Así, con el índice al día y sin caché, cuesta lo mismo
        que antes de la caché. El contenido es el `Record`, el texto, o None si
        no se pudo leer o el archivo sale de `.anchor/`.
        """
        result: dict[str, tuple[Path, str, Record | str | None]] = {}
        for path, item in self.store.load_cached():
            rel = path.relative_to(self.root).as_posix()
            if item is not None and item.outside:
                result[rel] = (path, "outside", None)  # no se lee lo que sale de .anchor/
                continue
            if item is not None and item.record is not None and item.content_hash is not None:
                result[rel] = (path, item.content_hash, item.record)
                continue
            try:
                text: str | None = read_record_text(path)
                digest = content_hash(text) or ""
            except RecordFormatError:
                try:
                    size = path.stat().st_size
                except OSError:
                    continue  # desapareció entre medias: es como si no estuviera
                text, digest = None, "unreadable:" + str(size)
            result[rel] = (path, digest, text)
        return result

    def _insert(self, db: sqlite3.Connection, rel: str, digest: str, content: Record | str | None) -> bool:
        record: Record | None = content if isinstance(content, Record) else None
        if isinstance(content, str):
            try:
                record = parse_record(content)
            except RecordFormatError:
                record = None
        db.execute("INSERT INTO files (path, hash, valid) VALUES (?, ?, ?)", (rel, digest, record is not None))
        if record is None:
            return False
        scope = json.dumps(record.scope, ensure_ascii=False)
        db.execute(
            "INSERT INTO records VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                rel, str(record.id), record.type, record.type.split(".")[0], str(record.status), record.title,
                record.category, record.importance, scope,
                record.created_at.isoformat(), record.updated_at.isoformat(), record.body,
            ),
        )
        db.execute(
            "INSERT INTO records_fts (path, title, body, category, scope) VALUES (?, ?, ?, ?, ?)",
            (rel, record.title, record.body, record.category or "", " ".join(record.scope)),
        )
        edges = [(str(record.id), str(target), "supersedes") for target in record.supersedes]
        if record.superseded_by:
            edges.append((str(record.id), str(record.superseded_by), "superseded_by"))
        edges.extend((str(record.id), str(link.target), link.type) for link in record.links)
        db.executemany("INSERT INTO edges VALUES (?, ?, ?, ?)", [(rel, *edge) for edge in edges])
        return True

    @staticmethod
    def _delete(db: sqlite3.Connection, rel: str) -> None:
        db.execute("DELETE FROM records_fts WHERE path = ?", (rel,))
        db.execute("DELETE FROM files WHERE path = ?", (rel,))  # records y edges en cascada

    def _ensure_schema(self) -> bool:
        """Crea el índice si falta o no sirve. Devuelve True si lo ha (re)creado.

        Lo que se hace depende de lo que se vio al comprobar, no de lo que hay
        después: si faltaba y otro proceso lo crea mientras tanto, se usa el
        suyo; sustituir un índice abierto por otro proceso falla en Windows."""
        state = self._schema_state()
        if state == "ok":
            return False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return self._install(self._build_empty(), replace=state == "broken")

    def _schema_ok(self) -> bool:
        return self._schema_state() == "ok"

    def _schema_state(self) -> str:
        """`ok`, `missing` o `broken`. Un índice bloqueado por otro proceso no
        está roto: ese error se propaga."""
        if not self.path.exists():
            return "missing"
        try:
            # `mode=rw`: si el archivo desaparece justo ahora, que no se cree uno vacío.
            db = sqlite3.connect(f"{self.path.as_uri()}?mode=rw", uri=True, timeout=self.busy_timeout)
            try:
                row = db.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
            finally:
                db.close()
        except sqlite3.OperationalError as error:
            if _is_busy(error):
                raise
            if not self.path.exists():
                return "missing"
            return "broken"  # p. ej. "no such table": no es un índice de ANCHOR
        except sqlite3.DatabaseError:
            return "broken"  # corrupto o no es una base de datos
        return "ok" if row is not None and row[0] == str(INDEX_SCHEMA_VERSION) else "broken"

    def _build_empty(self) -> Path:
        """Un índice vacío con el esquema actual, en un temporal junto al definitivo."""
        descriptor, name = tempfile.mkstemp(dir=self.path.parent, prefix=".index.", suffix=".tmp")
        os.close(descriptor)
        fresh = Path(name)
        try:
            db = sqlite3.connect(fresh)
            try:
                db.executescript(_SCHEMA)
                db.execute("INSERT INTO meta VALUES ('schema_version', ?)", (str(INDEX_SCHEMA_VERSION),))
                db.commit()
            finally:
                db.close()
        except BaseException:
            fresh.unlink(missing_ok=True)
            raise
        return fresh

    def _install(self, fresh: Path, *, replace: bool) -> bool:
        """Pone `fresh` en el sitio del índice. Sin `replace`, solo si aún no
        hay índice (si otro proceso acaba de crearlo, se usa el suyo).
        Devuelve True si ha puesto el suyo."""
        try:
            if replace:
                if self._schema_state() == "ok":
                    return False  # otro proceso ya lo arregló
                self._remove_side_files()
                try:
                    retry_on_permission_error(lambda: os.replace(fresh, self.path))
                except PermissionError:
                    if self._schema_state() == "ok":
                        return False  # lo sustituyó otro proceso y lo tiene abierto
                    raise
                return True
            try:
                os.link(fresh, self.path)  # falla si ya existe: nunca pisa el de otro
            except FileExistsError:
                return False
            except OSError:  # sistema de archivos sin enlaces duros
                if self.path.exists():
                    return False
                os.replace(fresh, self.path)
            return True
        finally:
            fresh.unlink(missing_ok=True)

    def _remove_side_files(self) -> None:
        """Diario y WAL del índice que se va a sustituir: aplicados al nuevo, lo romperían."""
        for suffix in ("-journal", "-wal", "-shm"):
            try:
                Path(str(self.path) + suffix).unlink(missing_ok=True)
            except PermissionError:
                pass  # en uso por otro proceso: entonces no está abandonado

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Una conexión por operación. Sin transacción implícita: quien escribe
        la abre (`BEGIN IMMEDIATE`) y aquí se confirma o se deshace."""
        db = sqlite3.connect(self.path, timeout=self.busy_timeout, isolation_level=None)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            yield db
            if db.in_transaction:
                db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()


INDEX_BUSY_MESSAGE = (
    "the search index is busy (another ANCHOR process is using it); try again in a moment"
)


def is_busy_error(error: BaseException) -> bool:
    """`True` si es el error de SQLite "bloqueado/ocupado" tras agotar la espera."""
    return isinstance(error, sqlite3.OperationalError) and _is_busy(error)


def _is_busy(error: sqlite3.OperationalError) -> bool:
    code = getattr(error, "sqlite_errorcode", None)
    if code is not None:
        return code & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
    return "locked" in str(error) or "busy" in str(error)


_WORD = re.compile(r"\w+", re.UNICODE)


def to_fts_query(text: str, *, any_word: bool = False) -> str | None:
    """Convierte el texto del usuario en una consulta FTS5 segura.

    El usuario no escribe sintaxis de FTS5: cada palabra va entre comillas,
    así que `AND`, `*`, `"`, `-` o `:` nunca rompen la consulta. La última
    palabra admite prefijo, para buscar mientras se escribe. Con `any_word`,
    basta con que aparezca una de las palabras (OR).
    """
    words = _WORD.findall(text)
    if not words:
        return None
    if not any_word:
        quoted = [f'"{word}"' for word in words]
        quoted[-1] += "*"
        return " ".join(quoted)
    # Modo pregunta: sin palabras vacías y con una raíz aproximada, para que
    # "protegemos" encuentre "protección" y "decided" encuentre "decision".
    content = [word for word in words if word.casefold() not in _STOPWORDS] or words
    stems = {_stem(word) for word in content}
    return " OR ".join(f'"{stem}"*' for stem in sorted(stems))


def _stem(word: str) -> str:
    """Raíz aproximada: las palabras largas se recortan a 5 caracteres."""
    return word[:5] if len(word) > 6 else word


# Palabras vacías frecuentes en preguntas, en español e inglés.
_STOPWORDS = frozenset(
    """
    a al algo como cómo con cual cuál cuales cuáles cuando cuándo de del donde dónde el ella en es esa ese
    eso esta este esto hay la las lo los mas más me mi no nos o para pero por porque que qué quien quién se
    si sí sin sobre su sus te tu un una uno unos unas y ya hemos hay usamos tenemos
    an and are as at be by can do does for from how i in is it of on or our should that the this to
    use we what when where which who why will with you
    """.split()
)
