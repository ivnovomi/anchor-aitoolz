"""Escribir una línea al final de un registro de eventos, entre procesos.

Solo biblioteca estándar (sin Pydantic): lo usan `EventLog.append` y la ruta
rápida del hook de antes de editar, con las mismas reglas:

- Un solo `os.write` de la línea entera sobre un descriptor
  `O_APPEND | O_BINARY`, con un bloqueo exclusivo tomado. En Windows el modo
  "a" no es atómico entre procesos: se perdían líneas y otras salían mezcladas.
- El bloqueo va en un archivo aparte (`.anchor/cache/events.lock`), que nadie
  lee: en Windows el bloqueo es obligatorio y, puesto en el propio registro,
  impedía leerlo; y un byte "lejos del final" deja de estarlo cuando el
  registro pasa de 2 GiB. Uno para todos los registros: escribir una línea
  dura milisegundos.
- Si el archivo de bloqueo no se puede abrir, la escritura FALLA (OSError).
  Antes se pasaba a bloquear un byte del propio registro, pero entonces un
  proceso con un método y otro con el otro no se excluían y las líneas
  podían mezclarse. Un `.anchor/cache/` que no se puede crear es un fallo
  de instalación que hay que ver, no algo que esconder. Si el archivo
  existe pero es de solo lectura, se abre para leer: bloquearlo funciona
  igual (`msvcrt.locking` y `flock` no necesitan escribir).
- Si la última línea quedó sin "\n" (editada a mano, o una escritura
  cortada), se cierra antes: si no, la línea nueva se pegaría a ella y se
  perderían las dos.
"""

import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def append_line(path: Path, data: bytes, *, lock_path: Path) -> None:
    """Añade `data` (una línea completa, acabada en `\n`) al final de `path`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0)
    descriptor = os.open(path, flags, 0o644)
    try:
        with _locked(lock_path):
            size = os.fstat(descriptor).st_size
            if size:
                os.lseek(descriptor, size - 1, os.SEEK_SET)
                if os.read(descriptor, 1) != b"\n":
                    data = b"\n" + data
            written = 0
            while written < len(data):
                written += os.write(descriptor, data[written:])
            os.fsync(descriptor)
    finally:
        os.close(descriptor)


def open_lock_file(lock_path: Path) -> int:
    """Abre (creándolo si falta) el archivo de bloqueo. OSError si no se puede."""
    binary = getattr(os, "O_BINARY", 0)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        return os.open(lock_path, os.O_RDWR | os.O_CREAT | binary, 0o644)
    except PermissionError:
        return os.open(lock_path, os.O_RDONLY | binary)  # existe, pero de solo lectura


@contextmanager
def _locked(lock_path: Path) -> Iterator[None]:
    lock_descriptor = open_lock_file(lock_path)
    try:
        with exclusive_lock(lock_descriptor):
            yield
    finally:
        os.close(lock_descriptor)


LOCK_TIMEOUT_SECONDS = 10.0


class exclusive_lock:  # noqa: N801 — se usa como `with exclusive_lock(fd):`
    """Bloqueo exclusivo de un archivo abierto, con espera acotada.

    En Windows, `msvcrt.locking` sobre el byte `offset` (todos los procesos
    bloquean el mismo); es obligatorio, así que solo se usa sobre archivos
    que nadie lee. En el resto, `fcntl.flock`, que es orientativo. Si no se
    consigue en `LOCK_TIMEOUT_SECONDS`, falla con TimeoutError en vez de
    colgarse.
    """

    def __init__(self, descriptor: int, offset: int = 0) -> None:
        self.descriptor = descriptor
        self.offset = offset

    def __enter__(self) -> None:
        deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
        delay = 0.001
        while not self._try_lock():
            if time.monotonic() >= deadline:
                raise TimeoutError("could not lock the event log (another process holds it)")
            time.sleep(delay)
            delay = min(delay * 2, 0.05)

    def __exit__(self, *_: object) -> None:
        if sys.platform == "win32":
            import msvcrt

            os.lseek(self.descriptor, self.offset, os.SEEK_SET)
            msvcrt.locking(self.descriptor, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(self.descriptor, fcntl.LOCK_UN)

    def _try_lock(self) -> bool:
        try:
            if sys.platform == "win32":
                import msvcrt

                # `locking` bloquea desde la posición actual; con O_APPEND cada
                # escritura va al final de todos modos.
                os.lseek(self.descriptor, self.offset, os.SEEK_SET)
                msvcrt.locking(self.descriptor, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True
