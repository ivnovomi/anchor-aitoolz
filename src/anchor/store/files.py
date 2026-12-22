"""Escritura segura de archivos (NFR-03)."""

import os
import tempfile
from pathlib import Path


def write_text_atomic(path: Path, text: str) -> None:
    """Escribe `text` en `path` (UTF-8, saltos de línea LF) de forma atómica.

    Primero escribe un archivo temporal en la misma carpeta, lo vuelca al disco
    y después lo pone en el sitio de `path` con `os.replace`, que es atómico:
    quien lea `path` verá el contenido anterior o el nuevo completo, nunca uno
    a medias. Si algo falla, el archivo original queda intacto.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temp_path = Path(temp_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as temp_file:
            temp_file.write(text)
            temp_file.flush()
            os.fsync(temp_file.fileno())
        os.replace(temp_path, path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
