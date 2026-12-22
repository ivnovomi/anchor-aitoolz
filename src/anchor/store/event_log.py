"""Registro de eventos: `.anchor/events/<YYYY-MM>/<session-id>.jsonl`.

Solo se añade al final (append-only): un evento por línea, en JSON. Cada
sesión escribe en su propio archivo, así dos ramas o dos agentes nunca editan
el mismo archivo y Git no tiene conflictos al fusionar (§7.1).
"""

import hashlib
import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from anchor.domain.event import Event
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

    def path_for(self, event: Event) -> Path:
        return self.base / f"{event.ts:%Y-%m}" / f"{event.session}.jsonl"

    def append(self, event: Event) -> Path:
        path = self.path_for(event)
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(event.model_dump(mode="json", by_alias=True), ensure_ascii=False, sort_keys=True)
        with path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(line + "\n")
            file.flush()
            os.fsync(file.fileno())
        return path

    def read_all(self) -> tuple[list[Event], list[BadLine]]:
        """Todos los eventos, ordenados por fecha, y las líneas que no se pudieron leer."""
        events: list[Event] = []
        bad: list[BadLine] = []
        for path, number, text in self._lines():
            try:
                events.append(Event.model_validate(json.loads(text)))
            except (json.JSONDecodeError, ValidationError) as error:
                bad.append(BadLine(path, number, str(error).splitlines()[0]))
        events.sort(key=lambda event: (event.ts, str(event.id)))
        return events, bad

    def _lines(self) -> Iterator[tuple[Path, int, str]]:
        for path in sorted(self.base.rglob("*.jsonl")):
            with path.open(encoding="utf-8") as file:
                for number, text in enumerate(file, start=1):
                    if text.strip():
                        yield path, number, text
