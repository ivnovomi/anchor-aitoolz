"""Registro de eventos: `.anchor/events/<YYYY-MM>/<session-id>.jsonl`.

Solo se añade al final (append-only): un evento por línea, en JSON. Cada
sesión escribe en su propio archivo, así dos ramas o dos agentes nunca editan
el mismo archivo y Git no tiene conflictos al fusionar (§7.1).
"""

import hashlib
import json
import os
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from anchor.domain.event import Event
from anchor.store.locking import (  # noqa: F401 — se reexportan los nombres de antes
    LOCK_TIMEOUT_SECONDS as _LOCK_TIMEOUT_SECONDS,
    append_line,
    exclusive_lock as _exclusive_lock,
    open_lock_file,
)
from anchor.store.project import anchor_dir


def content_hash(text: str | None) -> str | None:
    """Hash del contenido de un archivo, o `None` si no existía."""
    if text is None:
        return None
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class BadLine:
    """Una línea del registro que no se pudo leer como evento."""

    path: Path
    line: int
    problem: str


class EventLog:
    def __init__(self, root: Path) -> None:
        self.base = anchor_dir(root) / "events"

    @property
    def lock_path(self) -> Path:
        """Archivo de bloqueo de todos los registros (ver `anchor.store.locking`)."""
        return self.base.parent / "cache" / "events.lock"

    def check_writable(self) -> None:
        """Lanza OSError si ahora mismo no se podría añadir un evento (carpeta
        de eventos o archivo de bloqueo imposibles). Se llama ANTES de guardar
        un registro, para no dejar cambios sin su evento."""
        self.base.mkdir(parents=True, exist_ok=True)
        os.close(open_lock_file(self.lock_path))

    def path_for(self, event: Event) -> Path:
        return self.base / f"{event.ts:%Y-%m}" / f"{event.session}.jsonl"

    def append(self, event: Event) -> Path:
        """Añade el evento como una línea completa.

        Varios procesos pueden escribir en el mismo archivo (el hook, el
        servidor MCP y el CLI comparten `ANCHOR_SESSION`). En Windows el modo
        "a" no es atómico entre procesos: se perdían líneas y otras salían
        mezcladas. Por eso la línea entera va en un solo `os.write` sobre un
        descriptor `O_APPEND`, con un bloqueo exclusivo tomado: ver
        `anchor.store.locking.append_line`, que comparte la ruta rápida del
        hook.
        """
        path = self.path_for(event)
        line = json.dumps(event.model_dump(mode="json", by_alias=True), ensure_ascii=False, sort_keys=True)
        append_line(path, (line + "\n").encode("utf-8"), lock_path=self.lock_path)
        return path

    def read_all(self) -> tuple[list[Event], list[BadLine]]:
        """Todos los eventos, ordenados por fecha, y las líneas que no se pudieron leer."""
        located, bad = self.read_located()
        return [event for _, event in located], bad

    def read_located(self) -> tuple[list[tuple[Path, Event]], list[BadLine]]:
        """Como `read_all`, con el archivo de cada evento (para `doctor`)."""
        located: list[tuple[Path, Event]] = []
        bad: list[BadLine] = []
        for path, number, text, problem in self._lines():
            if text is None:
                bad.append(BadLine(path, number, problem or "unreadable"))
                continue
            try:
                located.append((path, Event.model_validate(json.loads(text))))
            except (json.JSONDecodeError, ValidationError) as error:
                bad.append(BadLine(path, number, str(error).splitlines()[0]))
        located.sort(key=lambda item: (item[1].ts, str(item[1].id)))
        return located, bad

    def unterminated(self) -> list[Path]:
        """Archivos cuya última línea no acaba en salto. Al leer se ignora (puede
        ser una escritura en curso), así que si se queda así, `doctor` lo dice."""
        found = []
        for path in sorted(self.base.rglob("*.jsonl")):
            # Una carpeta con ese nombre o un archivo sin permiso de lectura no
            # rompen nada: `_lines` ya lo cuenta como línea ilegible.
            try:
                with path.open("rb") as file:
                    file.seek(0, os.SEEK_END)
                    if file.tell() == 0:
                        continue
                    file.seek(-1, os.SEEK_END)
                    if file.read(1) != b"\n":
                        found.append(path)
            except OSError:
                continue
        return found

    def _lines(self) -> Iterator[tuple[Path, int, str | None, str | None]]:
        """`(archivo, número, texto, problema)` de cada línea completa; el texto
        es None (y el problema lo explica) si la línea no es UTF-8 válido o el
        archivo no se puede leer (número 0). Se lee en binario y se decodifica
        línea a línea: un solo byte malo (editado a mano, disco) no puede
        impedir leer todo lo demás (`recover`, el resumen al empezar)."""
        for path in sorted(self.base.rglob("*.jsonl")):
            try:
                data = path.read_bytes()
            except FileNotFoundError:
                continue  # desapareció entre medias
            except OSError as error:
                yield path, 0, None, f"cannot read the file: {error.strerror or error}"
                continue
            # Lo que va detrás del último "\n" es una escritura que aún no ha
            # terminado (las escrituras van completas, con su "\n"): no es un
            # error, se leerá la próxima vez.
            for number, raw in enumerate(data.split(b"\n")[:-1], start=1):
                if not raw.strip():
                    continue
                try:
                    text = raw.decode("utf-8") + "\n"
                except UnicodeDecodeError:
                    yield path, number, None, "the line is not valid UTF-8"
                    continue
                yield path, number, text, None
