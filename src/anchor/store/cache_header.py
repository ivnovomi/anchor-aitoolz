"""Formato, firma y comprobación de la caché de registros
(`.anchor/cache/records-v3.cache`).

Solo biblioteca estándar (sin Pydantic ni PyYAML), para que la ruta rápida
del hook de antes de editar use exactamente las mismas reglas que
`RecordStore.load_all`.

El archivo es una línea de firma y, detrás, el cuerpo en JSON (UTF-8):

    anchor-cache hmac-sha256 <64 hex>\n
    {"schema": "anchor.records-cache/3",
     "root": "<raíz del proyecto, resuelta y con normcase>",
     "anchor": "<versión de ANCHOR>",
     "record_schema": "anchor.record/1",
     "code": "sha256:<huella>" | "version:<...>",
     "validity": {"prefix": "<sys.prefix>",
                  "files": [["<ruta absoluta>", <mtime_ns>, <tamaño>], ...]} | null,
     "entries": {"<ruta relativa>": {"stat": [mtime_ns, tamaño, ino, dev, ctime_ns],
                                     "hash": "sha256:...", "record": {...}}}}

Firma: HMAC-SHA256, con una clave de 32 bytes por usuario guardada FUERA del
repositorio (`key_path`), sobre `"anchor-records-cache\0" + cuerpo`; el
cuerpo lleva la raíz, así que también queda firmada. Sin ella, cualquiera que deje un `.anchor/cache/` en un zip o un
tar podría hacer pasar por "en vigor" un registro que en el `.md` está
propuesto: el texto es la fuente de verdad y la caché no puede contradecirlo.
Una caché de otro usuario, de otra máquina o de otra carpeta (copiada) no
pasa la comprobación y se reescribe. Sin clave (no se puede crear ni leer)
no se usa la caché.

`anchor` y `code` los comprueba la ruta completa, que los recalcula (leer la
versión cuesta ~45 ms con importlib.metadata). `validity` es la prueba
barata de lo mismo: los archivos de los que salen `anchor` y `code` (el
código que decide la validez, los metadatos del paquete y los archivos de
versión de PyYAML y Pydantic), con su fecha y tamaño al escribir la caché.
Si todos siguen igual y el intérprete es el mismo, `anchor` y `code` también.
"""

import hashlib
import hmac
import json
import os
import sys
from pathlib import Path

CACHE_SCHEMA = "anchor.records-cache/3"
CACHE_FILE = "records-v3.cache"
RECORD_SCHEMA = "anchor.record/1"  # el mismo que `anchor.domain.record.RECORD_SCHEMA`
SIGNATURE_PREFIX = b"anchor-cache hmac-sha256 "
KEY_SIZE = 32
# Una caché más grande no es nuestra (1500 registros ocupan ~2 MB): ni se lee.
MAX_CACHE_BYTES = 64 * 1024 * 1024
# Como el "racy git": lo cambiado hace menos de esto no se guarda ni se usa.
# 2 s cubre la resolución de fecha de FAT y de algunos sistemas en red.
RACY_NS = 2_000_000_000


# --- firma de un archivo de registro ------------------------------------------------


def file_signature(stat: os.stat_result) -> list[int]:
    """`[mtime_ns, tamaño, ino, dev, ctime_ns]` de un archivo. `ctime_ns` solo
    en POSIX (cambio de metadatos); en Windows es la fecha de creación y va 0.
    En NTFS `st_ino` es el id del archivo: un `os.replace` lo cambia."""
    ctime = stat.st_ctime_ns if sys.platform != "win32" else 0
    return [stat.st_mtime_ns, stat.st_size, stat.st_ino, stat.st_dev, ctime]


def is_racy(stat: os.stat_result, now_ns: int) -> bool:
    """Cambiado hace demasiado poco para fiarse de su fecha."""
    return now_ns - stat.st_mtime_ns <= RACY_NS


def file_digest(path: Path | str) -> str | None:
    """`"sha256:<hex>"` de los bytes del archivo (lo mismo que
    `event_log.content_hash` de su texto UTF-8), o None si no se puede leer."""
    try:
        with open(path, "rb") as file:
            return "sha256:" + hashlib.sha256(file.read()).hexdigest()
    except OSError:
        return None


def content_matches(path: Path | str, entry: object) -> bool:
    """`True` si el contenido del archivo es el de la entrada de la caché.

    La firma (`file_signature`) no basta: en Windows, una edición en su sitio
    del mismo tamaño con la fecha restaurada no la cambia. Leer y resumir es
    poco al lado de analizar el YAML, y así el hash que se da siempre es el
    del contenido real."""
    if not isinstance(entry, dict) or not isinstance(entry.get("hash"), str):
        return False
    digest = file_digest(path)
    return digest is not None and hmac.compare_digest(digest, entry["hash"])


# --- clave por usuario --------------------------------------------------------------

_keys: dict[str, bytes] = {}


def key_path() -> Path | None:
    """Windows: `%LOCALAPPDATA%\\anchor\\cache-key`; resto:
    `${XDG_CACHE_HOME:-~/.cache}/anchor/cache-key`. `ANCHOR_CACHE_KEY_DIR`
    (ruta absoluta) pone la carpeta en otro sitio: lo usan las pruebas, para
    no tocar la clave de verdad ni mover `LOCALAPPDATA` (que también usa uv)."""
    override = os.environ.get("ANCHOR_CACHE_KEY_DIR", "")
    if os.path.isabs(override):
        return Path(override) / "cache-key"
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        return Path(base) / "anchor" / "cache-key" if base and os.path.isabs(base) else None
    base = os.environ.get("XDG_CACHE_HOME", "")
    if not os.path.isabs(base):  # la especificación XDG manda ignorar rutas relativas
        home = os.path.expanduser("~")
        if not os.path.isabs(home):
            return None
        base = os.path.join(home, ".cache")
    return Path(base) / "anchor" / "cache-key"


def read_key(*, create: bool = False) -> bytes | None:
    """La clave del usuario (creándola si falta y `create`), o `None` si no
    se puede tener una segura: entonces no se usa la caché."""
    path = key_path()
    if path is None:
        return None
    cached = _keys.get(str(path))
    if cached is not None:
        return cached
    key = _load_key(path)
    if key is None and create:
        _create_key(path)
        key = _load_key(path)
    if key is not None:
        _keys[str(path)] = key
    return key


def _load_key(path: Path) -> bytes | None:
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    except OSError:
        return None
    try:
        info = os.fstat(descriptor)
        if sys.platform != "win32" and (info.st_mode & 0o077 or info.st_uid != os.getuid()):
            return None  # otros la pueden leer o no es nuestra: no sirve para firmar
        data = os.read(descriptor, KEY_SIZE + 1)
    except OSError:
        return None
    finally:
        os.close(descriptor)
    return data if len(data) == KEY_SIZE else None


def _create_key(path: Path) -> None:
    """Crea la clave de forma atómica: se escribe aparte (0600) y se enlaza
    con `os.link`, que falla si ya existe; así dos procesos a la vez acaban
    con la misma clave. No se cambia el umask del proceso (es global y no es
    seguro entre hilos): los modos 0700/0600 explícitos bastan."""
    import secrets  # solo hace falta al crearla (~2 ms de importación)

    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temp = path.with_name(f".cache-key.{os.getpid()}.{secrets.token_hex(8)}.tmp")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        descriptor = os.open(temp, flags, 0o600)
    except OSError:
        return
    try:
        try:
            os.write(descriptor, secrets.token_bytes(KEY_SIZE))
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        try:
            os.link(temp, path)
        except FileExistsError:
            pass  # otro proceso ganó: se usa la suya
        except OSError:
            try:
                os.rename(temp, path)  # sin enlaces duros; en Windows falla si ya existe
            except OSError:
                pass
    except OSError:
        pass
    finally:
        try:
            os.unlink(temp)
        except OSError:
            pass


# --- firma y lectura ----------------------------------------------------------------


def root_id(root: Path | str) -> str:
    """La raíz del proyecto tal como se firma: resuelta y con `normcase`."""
    return os.path.normcase(str(Path(root).resolve()))


def _mac(key: bytes, body: bytes) -> str:
    return hmac.new(key, b"anchor-records-cache\0" + body, hashlib.sha256).hexdigest()


def dump_signed(payload: dict[str, object], root: Path | str, key: bytes) -> str:
    """El contenido del archivo: línea de firma + cuerpo. `payload["root"]`
    se pone aquí."""
    rid = root_id(root)
    body = json.dumps({**payload, "root": rid}, ensure_ascii=False, separators=(",", ":"))
    return SIGNATURE_PREFIX.decode() + _mac(key, body.encode("utf-8")) + "\n" + body


def load_verified_reason(path: Path, root: Path | str) -> tuple[dict[str, object] | None, str]:
    """Lee y comprueba la caché: `(cuerpo, "ok")` o `(None, motivo)`, con
    motivo `missing`, `too-large`, `no-key`, `corrupt`, `bad-signature`,
    `other-root` o `other-schema`. No mira `anchor`/`code` ni las entradas.
    Nunca lanza: lo que sea que haya en el archivo, como mucho es `corrupt`."""
    try:
        return _load_verified(Path(path), root)
    except Exception:  # noqa: BLE001 — una caché rara no puede romper `list`, `context` o el hook
        return None, "corrupt"


def _load_verified(path: Path, root: Path | str) -> tuple[dict[str, object] | None, str]:
    try:
        if os.stat(path).st_size > MAX_CACHE_BYTES:
            return None, "too-large"  # ni se abre
        with open(path, "rb") as file:
            data = file.read(MAX_CACHE_BYTES + 1)
    except OSError:
        return None, "missing"
    if len(data) > MAX_CACHE_BYTES:
        return None, "too-large"  # creció mientras se leía
    return verify_bytes(data, root)


def verify_bytes(data: bytes, root: Path | str) -> tuple[dict[str, object] | None, str]:
    """Como `load_verified_reason`, sobre el contenido ya leído. Nunca lanza."""
    try:
        return _verify(data, root)
    except Exception:  # noqa: BLE001
        return None, "corrupt"


def _verify(data: bytes, root: Path | str) -> tuple[dict[str, object] | None, str]:
    line, newline, body = data.partition(b"\n")
    if not newline or not line.startswith(SIGNATURE_PREFIX):
        return None, "corrupt"
    signature = line[len(SIGNATURE_PREFIX):]
    if len(signature) != 64 or any(c not in b"0123456789abcdef" for c in signature):
        return None, "corrupt"
    key = read_key()
    if key is None:
        return None, "no-key"
    if not hmac.compare_digest(signature, _mac(key, body).encode("ascii")):  # bytes con bytes
        return None, "bad-signature"
    try:
        header = json.loads(body)
    except ValueError:
        return None, "corrupt"
    if not isinstance(header, dict) or not isinstance(header.get("entries"), dict):
        return None, "corrupt"
    if header.get("root") != root_id(root):  # firmada, pero para otra carpeta (copiada)
        return None, "other-root"
    if header.get("schema") != CACHE_SCHEMA or header.get("record_schema") != RECORD_SCHEMA:
        return None, "other-schema"
    return header, "ok"


def load_verified(path: Path, root: Path | str) -> dict[str, object] | None:
    """La caché firmada por este usuario para esta raíz, o `None`."""
    return load_verified_reason(path, root)[0]


def stat_files(paths: list[str]) -> list[list[object]] | None:
    """`[[ruta, mtime_ns, tamaño], ...]`, o `None` si alguno no se puede mirar."""
    out: list[list[object]] = []
    for path in paths:
        try:
            stat = os.stat(path)
        except OSError:
            return None
        out.append([path, stat.st_mtime_ns, stat.st_size])
    return out


def validity_matches(header: object) -> bool:
    """`True` si la caché la escribió este mismo intérprete con el mismo código
    y la misma versión: mismo `sys.prefix` y los archivos de `validity` con
    la misma fecha y tamaño. Ante cualquier duda, `False` (y se lee todo)."""
    if not isinstance(header, dict):
        return False
    if header.get("schema") != CACHE_SCHEMA or header.get("record_schema") != RECORD_SCHEMA:
        return False
    validity = header.get("validity")
    if not isinstance(validity, dict) or validity.get("prefix") != sys.prefix:
        return False
    files = validity.get("files")
    if not isinstance(files, list) or not files:
        return False
    for item in files:
        if not (isinstance(item, list) and len(item) == 3 and isinstance(item[0], str)):
            return False
        path, mtime_ns, size = item
        try:
            stat = os.stat(path)
        except OSError:
            return False
        if stat.st_mtime_ns != mtime_ns or stat.st_size != size:
            return False
    return True
