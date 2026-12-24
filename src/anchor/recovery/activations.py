"""Quién puso en vigor cada registro, leído del registro de eventos sin pydantic.

Lo usan las dos rutas del hook antes de editar (la normal y la rápida,
`anchor.adapters.pre_edit_fast`), así que solo importa la biblioteca
estándar: la ruta rápida no puede cargar pydantic.

Se leen los `events/**/*.jsonl` cada vez, en bruto, y solo se analizan las
líneas de los tipos que activan (`record.accepted`, `record.superseded`).
No hay caché en disco: una caché sin firmar en `.anchor/cache/` (que no se
ve en Git ni en una revisión) podría hacer pasar por aceptada por un humano
una decisión que aceptó un agente. Si hiciera falta, iría firmada como la de
registros (`anchor.store.cache_header`).

Lo que dice un evento es lo que alguien escribió en un archivo de texto: un
actor `human:*` no prueba que lo hiciera un humano (ver `confirmation.py`).

Las líneas se validan con las mismas reglas que importan aquí: objeto JSON
con esquema `anchor.event/1`, `id`, `ts` con zona, `session`, `actor` válido
(`ACTOR_PATTERN`), `kind` y `subject` de texto y `data` objeto. Una línea mala
se ignora, como hace `EventLog.read_all`.
"""

import json
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ACCEPTED = "record.accepted"
SUPERSEDED = "record.superseded"
_KINDS = (f'"{ACCEPTED}"'.encode(), f'"{SUPERSEDED}"'.encode())
_EVENT_SCHEMA = "anchor.event/1"


@dataclass(frozen=True)
class Activation:
    """Lo que hace falta de un evento que puede activar un registro."""

    ts: datetime
    id: str
    kind: str
    subject: str
    actor: str
    status: str | None


def activators(events: Iterable[Activation]) -> dict[str, str]:
    """`id del registro → actor` del evento que lo dejó en vigor por última vez.

    Aceptar siempre activa (solo se acepta lo propuesto). Un
    `record.superseded` que deja activo un registro que ya lo estaba (el nuevo
    de una sustitución, si ya estaba aceptado) no cambia quién lo activó; si
    estaba propuesto, quien sustituye es quien lo pone en vigor. Los demás
    eventos no dejan nada activo. Se ordenan aquí por fecha (e id)."""
    status: dict[str, str] = {}
    result: dict[str, str] = {}
    for event in sorted(events, key=lambda e: (e.ts, e.id)):
        new = event.status
        if event.kind == ACCEPTED:
            result[event.subject] = event.actor
            new = "active"
        elif event.kind == SUPERSEDED and new == "active" and status.get(event.subject) != "active":
            result[event.subject] = event.actor
        if new is not None:
            status[event.subject] = new
    return result


def activators_for(root: Path, ids: Iterable[str], actor_pattern: str) -> dict[str, str]:
    """`activators` de solo estos registros, con la caché de arriba."""
    wanted = set(ids)
    if not wanted:
        return {}
    who = activators(e for e in read_activations(root, actor_pattern, wanted) if e.subject in wanted)
    return {i: who[i] for i in wanted if i in who}


def read_activations(root: Path, actor_pattern: str, only: set[str] | None = None) -> list[Activation]:
    """Los eventos que pueden activar algo, de los archivos. Con
    `only`, solo se analizan las líneas que nombran alguno de esos ids (el
    `subject` tiene que ser uno de ellos, así que las demás no cuentan)."""
    lines: list[str] = []
    for path in _event_files(root / ".anchor" / "events"):
        found = _scan(path)
        if found:
            lines += found
    if only is not None:
        lines = [line for line in lines if any(i in line for i in only)]
    pattern = re.compile(actor_pattern)
    return [event for event in map(lambda line: _parse(line, pattern), lines) if event is not None]


def _event_files(base: Path) -> list[str]:
    """Cada `*.jsonl` bajo `base` (como `rglob`, sin seguir enlaces de carpeta)."""
    out: list[str] = []
    pending = [str(base)]
    while pending:
        folder = pending.pop()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    pending.append(entry.path)
                elif entry.name.endswith(".jsonl") and entry.is_file():
                    out.append(entry.path)
            except OSError:
                continue
    return out


def _scan(path: str) -> list[str] | None:
    try:
        with open(path, "rb") as file:
            data = file.read()
    except OSError:
        return None
    if not any(kind in data for kind in _KINDS):
        return []
    found = []
    for line in data.split(b"\n")[:-1]:  # la última, sin "\n", aún se está escribiendo
        if any(kind in line for kind in _KINDS):
            try:
                found.append(line.decode("utf-8"))
            except UnicodeDecodeError:
                continue
    return found


def _parse(line: str, actor: re.Pattern[str]) -> Activation | None:
    try:
        value = json.loads(line)
    except ValueError:
        return None
    if not isinstance(value, dict) or value.get("schema") != _EVENT_SCHEMA:
        return None
    kind, subject, who, data = value.get("kind"), value.get("subject"), value.get("actor"), value.get("data", {})
    event_id, ts, session = value.get("id"), value.get("ts"), value.get("session")
    if kind not in (ACCEPTED, SUPERSEDED) or not isinstance(subject, str) or not isinstance(data, dict):
        return None
    if not isinstance(who, str) or not actor.fullmatch(who):
        return None
    if not isinstance(event_id, str) or not isinstance(session, str) or not isinstance(ts, str):
        return None
    try:
        when = datetime.fromisoformat(ts)
    except ValueError:
        return None
    if when.tzinfo is None:
        return None
    status = data.get("status")
    return Activation(when, event_id, kind, subject, who, status if isinstance(status, str) else None)
