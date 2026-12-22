"""Almacén de registros en `.anchor/records/<familia>/<id>.md`."""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from anchor.domain.record import Record
from anchor.store.files import write_text_atomic
from anchor.store.project import records_dir
from anchor.store.records import RecordFormatError, dump_record, parse_record


@dataclass(frozen=True)
class LoadedFile:
    """Resultado de leer un archivo: un registro válido o la lista de problemas."""

    path: Path
    record: Record | None
    problems: tuple[str, ...] = ()


class RecordStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.base = records_dir(root)

    def path_for(self, record: Record) -> Path:
        """Ruta canónica: la familia del tipo es la carpeta y el id, el nombre."""
        family = record.type.split(".", 1)[0]
        return self.base / family / f"{record.id}.md"

    def save(self, record: Record) -> Path:
        path = self.path_for(record)
        write_text_atomic(path, dump_record(record))
        return path

    def files(self) -> Iterator[Path]:
        """Todos los `.md` bajo `records/`, en orden estable."""
        yield from sorted(self.base.rglob("*.md"))

    def load_all(self) -> list[LoadedFile]:
        return [self._load(path) for path in self.files()]

    @staticmethod
    def _load(path: Path) -> LoadedFile:
        try:
            return LoadedFile(path, parse_record(read_record_text(path)))
        except RecordFormatError as error:
            return LoadedFile(path, None, tuple(error.problems))


def read_record_text(path: Path) -> str:
    """Texto exacto del archivo (sin traducir `\\r\\n`).

    Los errores de lectura se convierten en `RecordFormatError`, igual que los de
    formato, para que quien llame solo tenga que capturar una excepción.
    """
    try:
        with path.open(encoding="utf-8", newline="") as file:
            return file.read()
    except UnicodeDecodeError:
        raise RecordFormatError(["file is not valid UTF-8"]) from None
    except OSError as error:
        raise RecordFormatError([f"cannot read file: {error.strerror}"]) from None
