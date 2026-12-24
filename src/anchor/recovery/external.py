"""Detectar cambios en los registros hechos fuera de ANCHOR.

Cada evento guarda el hash del archivo después del cambio. Si el archivo
actual no coincide con el último hash conocido, alguien lo editó sin pasar
por ANCHOR (a mano, otro programa, un merge de Git...). Si un registro no
tiene ningún evento, se creó fuera de ANCHOR.

No es un error: editar a mano está permitido (FR-005). Pero el siguiente
agente tiene que saberlo, porque esos cambios no han pasado por revisión.
"""

from dataclasses import dataclass
from pathlib import Path

from anchor.domain.event import Event
from anchor.store.event_log import content_hash
from anchor.store.record_store import LoadedFile, read_record_text
from anchor.store.records import RecordFormatError


@dataclass(frozen=True)
class ExternalChange:
    path: Path
    record_id: str | None
    kind: str  # "edited" o "created"


def external_changes(files: list[LoadedFile], events: list[Event]) -> list[ExternalChange]:
    last_hash: dict[str, object] = {}
    for event in events:  # ya vienen ordenados por fecha
        if event.subject is not None and "after_hash" in event.data:
            last_hash[str(event.subject)] = event.data["after_hash"]

    changes = []
    for item in files:
        if item.record is None:
            continue  # los inválidos ya los informa doctor
        record_id = str(item.record.id)
        if record_id not in last_hash:
            changes.append(ExternalChange(item.path, record_id, "created"))
        elif _current_hash(item) != last_hash[record_id]:
            changes.append(ExternalChange(item.path, record_id, "edited"))
    return changes


def _current_hash(item: LoadedFile) -> str | None:
    """Hash del archivo tal como se leyó. Si el almacén ya lo calculó al leerlo
    (`LoadedFile.content_hash`), no se vuelve a abrir el archivo: con cientos de
    registros, la segunda lectura se nota. Si desapareció o no se puede leer
    entre medias, cuenta como cambiado (`None` no coincide con ningún hash)."""
    known = getattr(item, "content_hash", None)
    if isinstance(known, str):
        return known
    try:
        return content_hash(read_record_text(item.path))
    except RecordFormatError:
        return None
