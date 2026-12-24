"""Escritura segura de archivos (NFR-03)."""

import os
import time
from collections.abc import Callable
from pathlib import Path

# En Windows, `os.replace` falla con PermissionError (WinError 5) si otro
# proceso tiene abierto el archivo de destino en ese instante, y abrir un
# archivo que se está reemplazando también puede fallar igual. Es una
# carrera de milisegundos: se reintenta con espera creciente y, si sigue
# fallando pasado ~2 s, el error se propaga.
_RETRY_DELAYS = (0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.8)


def retry_on_permission_error[T](operation: Callable[[], T]) -> T:
    """Ejecuta `operation` reintentando solo ante PermissionError."""
    for delay in _RETRY_DELAYS:
        try:
            return operation()
        except PermissionError:
            time.sleep(delay)
    return operation()


def write_text_atomic(path: Path, text: str, *, retry: bool = True) -> None:
    """Escribe `text` en `path` (UTF-8, saltos de línea LF) de forma atómica.

    Primero escribe un archivo temporal en la misma carpeta, lo vuelca al disco
    y después lo pone en el sitio de `path` con `os.replace`, que es atómico:
    quien lea `path` verá el contenido anterior o el nuevo completo, nunca uno
    a medias. Si algo falla, el archivo original queda intacto.

    Con `retry=False` no se reintenta el reemplazo: para cachés, donde es
    mejor no escribir que esperar.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    import tempfile  # aquí: importarlo cuesta ~15 ms (shutil) y la ruta rápida no escribe

    descriptor, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temp_path = Path(temp_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as temp_file:
            temp_file.write(text)
            temp_file.flush()
            os.fsync(temp_file.fileno())
        if retry:
            retry_on_permission_error(lambda: os.replace(temp_path, path))
        else:
            os.replace(temp_path, path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
