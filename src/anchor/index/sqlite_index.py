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
borra y se reconstruye: es una caché, nunca contiene nada que no esté en los
archivos.
"""

import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from anchor.domain.record import Record, Status
from anchor.store.event_log import content_hash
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
    def __init__(self, root: Path) -> None:
        self.root = root
        self.path = anchor_dir(root) / "cache" / "index.sqlite"
        self.store = RecordStore(root)

    # --- Sincronización -------------------------------------------------------

    def sync(self) -> SyncReport:
        """Pone el índice al día con los archivos: solo toca lo que cambió."""
        rebuilt = self._ensure_schema()
        current = self._current_hashes()
        with self._connect() as db:
            indexed = dict(db.execute("SELECT path, hash FROM files").fetchall())
            added = updated = unchanged = invalid = 0
            for rel, (path, digest, text) in current.items():
                if indexed.get(rel) == digest:
                    unchanged += 1
                    continue
                if rel in indexed:
                    self._delete(db, rel)
                    updated += 1
                else:
                    added += 1
                if not self._insert(db, rel, digest, text):
                    invalid += 1
            removed = 0
            for rel in indexed.keys() - current.keys():
                self._delete(db, rel)
                removed += 1
        return SyncReport(added, updated, removed, unchanged, invalid, rebuilt)

    def rebuild(self) -> SyncReport:
        """Borra el índice y lo crea de cero (`anchor index rebuild`)."""
        self._remove_files()
        report = self.sync()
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

    def _current_hashes(self) -> dict[str, tuple[Path, str, str | None]]:
        """`ruta relativa → (ruta, hash, texto)`; el texto es None si no se pudo leer."""
        result: dict[str, tuple[Path, str, str | None]] = {}
        for path in self.store.files():
            rel = path.relative_to(self.root).as_posix()
            try:
                text: str | None = read_record_text(path)
                digest = content_hash(text) or ""
            except RecordFormatError:
                text, digest = None, "unreadable:" + str(path.stat().st_size)
            result[rel] = (path, digest, text)
        return result

    def _insert(self, db: sqlite3.Connection, rel: str, digest: str, text: str | None) -> bool:
        record: Record | None = None
        if text is not None:
            try:
                record = parse_record(text)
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
        """Crea el índice si falta o no sirve. Devuelve True si lo ha (re)creado."""
        if self._schema_ok():
            return False
        self._remove_files()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(_SCHEMA)
            db.execute("INSERT INTO meta VALUES ('schema_version', ?)", (str(INDEX_SCHEMA_VERSION),))
        return True

    def _schema_ok(self) -> bool:
        if not self.path.exists():
            return False
        try:
            with self._connect() as db:
                row = db.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        except sqlite3.DatabaseError:
            return False
        return row is not None and row[0] == str(INDEX_SCHEMA_VERSION)

    def _remove_files(self) -> None:
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(self.path) + suffix).unlink(missing_ok=True)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Una conexión por operación; todo lo de dentro es una transacción."""
        db = sqlite3.connect(self.path)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db
        finally:
            db.close()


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
