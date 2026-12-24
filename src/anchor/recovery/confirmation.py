"""Decisiones y restricciones en vigor que ningún humano aceptó.

Regla del dueño (dec_01MAJFT5ADFHBG1K1D0Y7RW3DR): que solo un humano acepte
es una norma de trabajo, no un candado. ANCHOR no lo impide; avisa. Un
registro obliga a los agentes cuando está en vigor, así que hay que saber
quién lo puso en vigor:

- el evento que lo activó (`record.accepted`, o `record.superseded` cuando
  sustituyó a otro y pasó a `active`) lo firmó un actor que no es `human:*`
  (un agente, un plugin, un importador); o
- no hay ningún evento que lo activara: se escribió ya activo a mano, o se le
  cambió el estado en el archivo, fuera de ANCHOR.

Solo se mira la activación: editar a mano un registro ya aceptado sigue
saliendo en los cambios hechos fuera de ANCHOR (`external.py`), como antes.
El actor es el que figura en el evento; quien escribe `--actor human:...`
desde una terminal se hace pasar por humano, y eso no se puede ver aquí.

Es una señal de buena fe, no una prueba: los eventos son líneas de texto en
`.anchor/events/` y cualquiera que pueda escribir en el repositorio puede
añadir o cambiar una para que una aceptación parezca de un humano. Marcar
"no confirmada" sirve para lo honrado (un agente que aceptó por su cuenta);
lo contrario, "aceptada por un humano", no garantiza nada. Para eso está la
revisión de los cambios en `.anchor/` (Git).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from anchor.domain.event import Event, EventKind
from anchor.domain.record import ACTOR_PATTERN, Record, Status
from anchor.recovery.activations import Activation
from anchor.recovery.activations import activators as _activators
from anchor.recovery.activations import activators_for as _activators_for

_ACTIVATING = (EventKind.RECORD_ACCEPTED, EventKind.RECORD_SUPERSEDED)


@dataclass(frozen=True)
class Unconfirmed:
    record: Record
    activated_by: str | None  # actor del evento que lo puso en vigor; None si no hay
    outside: bool = False  # además, cambiado fuera de ANCHOR después

    @property
    def why(self) -> str:
        if self.activated_by is None:
            text = "no acceptance recorded (made active outside ANCHOR)"
        else:
            text = f"accepted by {self.activated_by}, not by a human"
        return text + ("; also changed outside ANCHOR" if self.outside else "")


def is_binding(record: Record) -> bool:
    """Lo que obliga a los agentes: decisiones y restricciones en vigor."""
    return record.status is Status.ACTIVE and (record.type == "memory.decision" or record.type.startswith("policy."))


def activators(events: Iterable[Event]) -> dict[str, str]:
    """`id del registro → actor` del evento que lo dejó en vigor por última vez
    (reglas en `activations.activators`, la misma función que usa el hook)."""
    return _activators(
        Activation(e.ts, str(e.id), str(e.kind), str(e.subject), e.actor,
                   status if isinstance(status := e.data.get("status"), str) else None)
        for e in events
        if e.kind in _ACTIVATING and e.subject is not None
    )


def unconfirmed(records: Iterable[Record], events: Iterable[Event],
                outside: Iterable[str] = ()) -> list[Unconfirmed]:
    """Los registros en vigor sin aceptación humana, en el orden de `records`.
    `outside`: ids que además se cambiaron fuera de ANCHOR (se dice en el motivo)."""
    who = activators(events)
    changed = set(outside)
    result = []
    for record in records:
        if not is_binding(record):
            continue
        actor = who.get(str(record.id))
        if actor is None or not actor.startswith("human:"):
            result.append(Unconfirmed(record, actor, str(record.id) in changed))
    return result


def activators_for(root: Path, ids: Iterable[str]) -> dict[str, str]:
    """`activators` solo para unos pocos registros, sin leer todo el registro de
    eventos con pydantic: lo que necesita el hook antes de editar. Las dos rutas
    del hook (la normal y la rápida) usan esta misma lectura, con su caché."""
    return _activators_for(root, ids, ACTOR_PATTERN)
