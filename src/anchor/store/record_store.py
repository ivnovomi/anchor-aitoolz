"""Almacén de registros en `.anchor/records/<familia>/<id>.md`.

Caché de registros ya leídos (decisión dec_01MAJFT41GBVRNP4A7T6PZ0041):
leer y validar el YAML de cada archivo es casi todo el coste de `context`,
`recover` y `doctor`. `load_all` guarda en `.anchor/cache/records-v3.cache`
los registros válidos ya validados, con la firma de su archivo (fecha en ns,
tamaño, ino, dev y, en POSIX, ctime) y el hash de su contenido. La próxima vez
cada archivo se lee y se resume (barato), pero solo se analiza el YAML de los
que no coinciden. El formato y la firma HMAC están en
`anchor.store.cache_header`. Reglas:

- La caché va firmada con una clave del usuario guardada fuera del
  repositorio, y ligada a la carpeta del proyecto: una caché copiada,
  descomprimida de un tar o retocada no se usa (podría hacer pasar por "en
  vigor" lo que el `.md` dice que está propuesto). Sin clave, no hay caché.

- Los archivos de texto siguen siendo la fuente de verdad. Borrar la caché
  no pierde nada; si está rota, es de otra versión o una entrada no pasa la
  validación de Pydantic, se lee el archivo.
- La cabecera lleva una huella del código que decide qué es válido
  (`_code_fingerprint`): si cambia el lector de YAML o el modelo, aunque no
  cambie la versión, se descarta la caché entera.
- Regla "racy" de Git: un archivo cambiado hace menos de `RACY_NS` no se
  guarda, porque otra edición del mismo tamaño en el mismo instante tendría
  la misma fecha y no se notaría.
- Solo se guardan registros válidos y dentro de `.anchor/`. Lo inválido se
  lee siempre (es raro), así que los mensajes de error son los de siempre.
- Escribirla es lo de menos: si no se puede (carpeta de solo lectura, otro
  proceso la tiene abierta), se sigue sin caché. Si dos procesos la escriben
  a la vez, gana el último; cada entrada se comprueba igual al usarla.

Además, `memory_cache` guarda los `LoadedFile` en memoria para un proceso
que vive mucho (el servidor MCP): basta un `stat` por archivo en cada
llamada.
"""

import hashlib
import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from anchor.domain.ids import IdKind, RecordId
from anchor.domain.record import RECORD_SCHEMA, Record
from anchor.store.cache_header import (  # puro, sin Pydantic
    CACHE_FILE,
    CACHE_SCHEMA,
    dump_signed,
    file_signature,
    is_racy,
    load_verified_reason,
    read_key,
    stat_files,
)
from anchor.store.event_log import content_hash
from anchor.store.files import retry_on_permission_error, write_text_atomic
from anchor.store.project import anchor_dir, records_dir
from anchor.store.records import RecordFormatError, dump_record, parse_record

# Carpeta de cada prefijo de id (§7.2): `dec` y `mem` comparten `memory/`.
_FAMILY_OF_KIND = {
    IdKind.DECISION: "memory",
    IdKind.MEMORY: "memory",
    IdKind.RESEARCH: "research",
    IdKind.POLICY: "policy",
    IdKind.TASK: "task",
    IdKind.CHECKPOINT: "checkpoint",
}


# Firma de un archivo: `cache_header.file_signature` (mtime, tamaño, ino, dev, ctime).
type _Signature = tuple[int, ...]
# Caché en memoria: ruta relativa → (firma, archivo leído).
type MemoryCache = dict[str, tuple[_Signature, "LoadedFile"]]

_MEMO: ContextVar[dict[str, MemoryCache] | None] = ContextVar("anchor_record_memo", default=None)


@contextmanager
def memory_cache(memo: dict[str, MemoryCache]) -> Iterator[None]:
    """Dentro del bloque, `load_all` guarda y reutiliza los registros en `memo`
    (por proyecto), revalidados con un `stat`. Para procesos de larga vida."""
    token = _MEMO.set(memo)
    try:
        yield
    finally:
        _MEMO.reset(token)


def _active_memo() -> dict[str, MemoryCache] | None:
    return _MEMO.get()


_version: str | None = None


def _anchor_version() -> str:
    global _version
    if _version is None:
        from anchor import __version__

        _version = __version__
    return _version


# Módulos cuyo código decide si un texto es un registro válido y qué contiene.
_VALIDITY_MODULES = (
    "anchor.store.safe_yaml",
    "anchor.store.frontmatter",
    "anchor.store.records",
    "anchor.domain.record",
    "anchor.domain.ids",
)

_fingerprint: str | None = None
# Archivos de los que salen la versión y la huella (para `validity`), o None
# si alguno no se conoce: entonces la cabecera no lleva prueba barata.
_evidence: list[str] | None = None


def _version_file() -> str | None:
    """El archivo de metadatos del que sale `__version__`."""
    try:
        from importlib.metadata import distribution

        folder = getattr(distribution("anchor-aitoolz"), "_path", None)
    except Exception:  # noqa: BLE001 — sin metadatos, no hay prueba barata
        return None
    return str(Path(folder) / "METADATA") if folder is not None else None


def _code_fingerprint() -> str:
    """Huella del código que decide la validez, calculada una vez por proceso.

    sha256 sobre el código fuente de `_VALIDITY_MODULES` y las versiones de
    PyYAML y Pydantic. Si algún `.py` no se puede leer (paquete instalado
    solo con `.pyc` o dentro de un zip), la huella es solo la versión de
    ANCHOR y esas dos: es lo único que se puede saber.
    """
    global _fingerprint, _evidence
    if _fingerprint is None:
        import pydantic
        import pydantic.version
        import yaml

        libraries = f"anchor={_anchor_version()};pyyaml={yaml.__version__};pydantic={pydantic.VERSION}"
        digest = hashlib.sha256(libraries.encode())
        sources: list[str] = []
        try:
            for name in _VALIDITY_MODULES:
                module = sys.modules.get(name) or __import__(name, fromlist=["_"])
                with open(module.__file__, "rb") as source:  # type: ignore[arg-type]
                    digest.update(name.encode() + b"\0" + source.read() + b"\0")
                sources.append(os.path.abspath(module.__file__))  # type: ignore[arg-type]
            _fingerprint = "sha256:" + digest.hexdigest()
        except (AttributeError, TypeError, OSError):
            _fingerprint = "version:" + libraries
            sources = []
        version_file = _version_file()
        library_files = [getattr(yaml, "__file__", None), getattr(pydantic.version, "__file__", None)]
        if sources and version_file and all(library_files):
            _evidence = [*sources, version_file, *(os.path.abspath(f) for f in library_files if f)]
        else:
            _evidence = None
    return _fingerprint


def _validity() -> dict[str, object] | None:
    """La prueba barata de `anchor` y `code` (ver `anchor.store.cache_header`)."""
    _code_fingerprint()
    files = stat_files(_evidence) if _evidence else None
    return {"prefix": sys.prefix, "files": files} if files else None


class RecordNotFoundError(LookupError):
    """No hay ningún archivo con ese id en `.anchor/records/`."""


class UnsafePathError(RecordFormatError):
    """La ruta de un registro, una vez resuelta, queda fuera de `.anchor/`
    (por ejemplo, una carpeta de `records/` que es un enlace o una junction)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        super().__init__([f"{path.as_posix()} resolves outside .anchor/; refusing to use it"])


@dataclass(frozen=True)
class LoadedFile:
    """Resultado de leer un archivo: un registro válido o la lista de problemas."""

    path: Path
    record: Record | None
    problems: tuple[str, ...] = ()
    outside: bool = False  # la ruta resuelta sale de `.anchor/`: no se ha leído
    # Hash del texto leído (el mismo que guardan los eventos), para que
    # `recover` no tenga que volver a abrir cada archivo. Solo en los válidos.
    content_hash: str | None = None


class RecordStore:
    def __init__(self, root: Path, *, use_cache: bool = True) -> None:
        self.root = root
        self.base = records_dir(root)
        self.use_cache = use_cache
        # Por qué se descartó la caché en la última lectura, si fue por la
        # firma (`doctor` lo avisa): "bad-signature" o None.
        self.cache_rejected: str | None = None
        # Carpeta → si resuelve dentro de `.anchor/`. Un almacén vive lo que una
        # operación, así que la caché no se queda vieja.
        self._inside_cache: dict[Path, bool] = {}

    def path_for(self, record: Record) -> Path:
        """Ruta canónica: la familia del tipo es la carpeta y el id, el nombre."""
        family = record.type.split(".", 1)[0]
        return self.base / family / f"{record.id}.md"

    def is_inside(self, path: Path) -> bool:
        """`True` si `path`, con enlaces y junctions resueltos, sigue dentro de `.anchor/`.

        `resolve()` es caro en Windows y se llamaría una vez por registro: se
        resuelve cada carpeta una sola vez y el archivo solo si él mismo es
        un enlace."""
        if not self._resolves_inside(path.parent):
            return False
        try:
            is_link = path.is_symlink() or path.is_junction()
        except OSError:
            return False
        return not is_link or self._resolve_check(path)

    def _resolves_inside(self, folder: Path) -> bool:
        if folder not in self._inside_cache:
            self._inside_cache[folder] = self._resolve_check(folder)
        return self._inside_cache[folder]

    def _resolve_check(self, path: Path) -> bool:
        try:
            path.resolve().relative_to(anchor_dir(self.root).resolve())
        except (ValueError, OSError):
            return False
        return True

    def save(self, record: Record) -> Path:
        path = self.path_for(record)
        # Se comprueba la carpeta antes de crearla o escribir: si `records/task`
        # apunta fuera del proyecto, no se escribe nada.
        if not self.is_inside(path):
            raise UnsafePathError(path)
        write_text_atomic(path, dump_record(record))
        return path

    def find(self, record_id: RecordId | str) -> Path:
        """Archivo de un registro por su id.

        El id se valida antes de tocar el disco (nunca llega texto libre a un
        patrón de búsqueda). Se mira primero la carpeta de su familia y, si no
        está ahí (archivo movido a mano, lo que `doctor` señala), en todas.
        """
        if not isinstance(record_id, RecordId):
            record_id = RecordId.parse(record_id.strip())
        family = _FAMILY_OF_KIND.get(record_id.kind)
        if family is None:
            raise RecordNotFoundError(f"{record_id} is not a record id")
        name = f"{record_id}.md"
        canonical = self.base / family / name
        candidates = [canonical] if canonical.is_file() else sorted(self.base.rglob(name))
        for path in candidates:
            if self.is_inside(path):
                return path
        raise RecordNotFoundError(f"no record with id {record_id}")

    def files(self) -> Iterator[Path]:
        """Todos los `.md` bajo `records/`, en orden estable."""
        yield from sorted(self.base.rglob("*.md"))

    @property
    def cache_path(self) -> Path:
        return anchor_dir(self.root) / "cache" / CACHE_FILE

    def load_all(self) -> list[LoadedFile]:
        """Todos los archivos de `records/`, leídos y validados (o con sus problemas).

        Con caché o sin ella el resultado es idéntico; ver la cabecera."""
        if not self.use_cache:
            return [self._load(path) if self.is_inside(path) else _outside(path) for path in self.files()]
        return [item for _, item in self._scan(parse=True)]  # type: ignore[misc]

    def load_cached(self) -> list[tuple[Path, LoadedFile | None]]:
        """Como `load_all`, pero lo que no está en la caché no se lee: va con
        `None` y quien llama decide (el índice solo analiza lo que cambió).
        Lo de fuera de `.anchor/` va como en `load_all`. No escribe la caché."""
        if not self.use_cache:
            return [(path, None if self.is_inside(path) else _outside(path)) for path in self.files()]
        return self._scan(parse=False)

    def _scan(self, *, parse: bool) -> list[tuple[Path, LoadedFile | None]]:
        now = time.time_ns()
        memos = _active_memo()
        memo: MemoryCache | None = None
        if memos is not None:
            memo = memos.setdefault(str(self.root.resolve()), {})
        disk: dict[str, object] | None = None  # se lee solo si hace falta
        keep: dict[str, object] = {}  # entradas válidas para la próxima vez
        dirty = False
        result: list[tuple[Path, LoadedFile | None]] = []
        seen: set[str] = set()

        for path in self.files():
            if not self.is_inside(path):
                result.append((path, _outside(path)))  # nunca se mira la caché para estos
                continue
            rel = path.relative_to(self.root).as_posix()
            seen.add(rel)
            # Una sola apertura por archivo: `fstat` (firma) y los bytes (hash,
            # y el texto si hay que analizarlo). En Windows `stat` también abre
            # el archivo, así que esto cuesta casi lo mismo que un `stat` más.
            try:
                stat, data = _read_with_stat(path)
            except OSError:
                result.append((path, self._load(path) if parse else None))  # con sus reintentos
                continue
            real_digest = "sha256:" + hashlib.sha256(data).hexdigest()
            signature = tuple(file_signature(stat))
            trusted = not is_racy(stat, now)

            item: LoadedFile | None = None
            entry: object = None
            # Un acierto (en memoria o en disco) se comprueba con el hash de
            # los bytes del archivo: la firma sola no ve una edición en su sitio
            # del mismo tamaño con la fecha restaurada (en Windows ctime es 0).
            if trusted and memo is not None:
                hit = memo.get(rel)
                if hit is not None and hit[0] == signature and hit[1].content_hash == real_digest:
                    item = hit[1]
            if trusted:
                if disk is None and item is None:
                    disk = self._read_cache()
                entry = disk.get(rel) if disk is not None else None
                if not _matches(entry, signature):
                    entry = None
                elif isinstance(entry, dict) and entry.get("hash") != real_digest:
                    entry = None
                if item is None and entry is not None:
                    item = _from_entry(path, entry)
                    if item is None:
                        entry = None  # entrada mala: se lee el archivo y se reescribe
            if item is None:
                if not parse:
                    result.append((path, None))
                    continue
                item = _from_bytes(path, data, real_digest)

            if trusted and item.record is not None:
                if entry is None and disk is not None:
                    entry = _to_entry(item, signature)
                    dirty = True
                if entry is not None:
                    keep[rel] = entry
                if memo is not None:
                    memo[rel] = (signature, item)
            elif memo is not None:
                memo.pop(rel, None)
            result.append((path, item))

        if memo is not None and parse:
            for rel in memo.keys() - seen:
                del memo[rel]
        if parse and disk is not None and (dirty or keep.keys() != disk.keys()):
            self._write_cache(keep)
        return result

    def _read_cache(self) -> dict[str, object]:
        """Las entradas de la caché, o `{}` si falta, no está firmada por este
        usuario para esta carpeta, está rota o es de otra versión o código."""
        data, reason = load_verified_reason(self.cache_path, self.root)
        self.cache_rejected = reason if reason == "bad-signature" else None
        if data is None or data.get("anchor") != _anchor_version() or data.get("code") != _code_fingerprint():
            return {}
        return data["entries"]  # type: ignore[return-value]

    def _write_cache(self, entries: dict[str, object]) -> None:
        key = read_key(create=True)
        if key is None:
            return  # sin una clave segura no se usa la caché
        payload = {
            "schema": CACHE_SCHEMA,
            "anchor": _anchor_version(),
            "record_schema": RECORD_SCHEMA,
            "code": _code_fingerprint(),
            "validity": _validity(),
            "entries": entries,
        }
        try:
            write_text_atomic(self.cache_path, dump_signed(payload, self.root, key), retry=False)
        except OSError:
            pass  # sin caché se funciona igual; la próxima vez se intentará otra vez

    @staticmethod
    def _load(path: Path) -> LoadedFile:
        try:
            text = read_record_text(path)
            return LoadedFile(path, parse_record(text), content_hash=content_hash(text))
        except RecordFormatError as error:
            return LoadedFile(path, None, tuple(error.problems))


def _read_with_stat(path: Path) -> tuple[os.stat_result, bytes]:
    """`fstat` y contenido del archivo, con una sola apertura. `fstat` da el
    mismo ino/dev/fecha que `os.stat` (comprobado también en NTFS)."""
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        stat = os.fstat(descriptor)
        chunks = []
        while chunk := os.read(descriptor, max(stat.st_size, 65536)):
            chunks.append(chunk)
        return stat, b"".join(chunks)
    finally:
        os.close(descriptor)


def _from_bytes(path: Path, data: bytes, digest: str) -> LoadedFile:
    """Lo mismo que `RecordStore._load`, a partir de los bytes ya leídos."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return LoadedFile(path, None, ("file is not valid UTF-8",))
    try:
        return LoadedFile(path, parse_record(text), content_hash=digest)
    except RecordFormatError as error:
        return LoadedFile(path, None, tuple(error.problems))


def _matches(entry: object, signature: _Signature) -> bool:
    return isinstance(entry, dict) and entry.get("stat") == list(signature)


def _from_entry(path: Path, entry: object) -> LoadedFile | None:
    """Un registro de la caché, validado otra vez con Pydantic; `None` si no sirve."""
    try:
        assert isinstance(entry, dict)
        digest = entry["hash"]
        if not isinstance(digest, str):
            return None
        return LoadedFile(path, Record.model_validate(entry["record"]), content_hash=digest)
    except Exception:  # noqa: BLE001 — cualquier cosa rara en la caché: se lee el archivo
        return None


def _to_entry(item: LoadedFile, signature: _Signature) -> dict[str, object]:
    assert item.record is not None
    return {
        "stat": list(signature),
        "hash": item.content_hash,
        "record": item.record.model_dump(mode="json", by_alias=True),
    }


def _outside(path: Path) -> LoadedFile:
    return LoadedFile(path, None, ("resolves outside .anchor/ (link or junction); not read",), outside=True)


def read_record_text(path: Path) -> str:
    """Texto exacto del archivo (sin traducir `\\r\\n`).

    Los errores de lectura se convierten en `RecordFormatError`, igual que los de
    formato, para que quien llame solo tenga que capturar una excepción. Un
    PermissionError pasajero (Windows, mientras otro proceso reemplaza el
    archivo) se reintenta antes de darlo por error.
    """

    def read() -> str:
        with path.open(encoding="utf-8", newline="") as file:
            return file.read()

    try:
        return retry_on_permission_error(read)
    except UnicodeDecodeError:
        raise RecordFormatError(["file is not valid UTF-8"]) from None
    except OSError as error:
        raise RecordFormatError([f"cannot read file: {error.strerror}"]) from None
