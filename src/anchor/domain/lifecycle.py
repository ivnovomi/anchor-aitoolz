"""Ciclo de vida de los registros (§7.4, FR-202).

    proposed ──accept──► active ──supersede──► superseded
       │                   │
       └──reject──► rejected └──archive──► archived

Prohibido salir de `superseded` o de `rejected` (se crea un registro nuevo).
`archived` también es final por ahora. Cada función devuelve registros
nuevos (los modelos son inmutables) y nunca borra nada.
"""

from datetime import datetime

from anchor.domain.record import Record, Status


class TransitionError(ValueError):
    """La operación no está permitida desde el estado actual del registro."""


def accept(record: Record, now: datetime) -> Record:
    _require(record, Status.PROPOSED, "accept")
    return _change(record, now, status=Status.ACTIVE)


def reject(record: Record, now: datetime) -> Record:
    _require(record, Status.PROPOSED, "reject")
    return _change(record, now, status=Status.REJECTED)


def archive(record: Record, now: datetime) -> Record:
    _require(record, Status.ACTIVE, "archive")
    return _change(record, now, status=Status.ARCHIVED)


def supersede(old: Record, new: Record, now: datetime) -> tuple[Record, Record]:
    """`new` sustituye a `old`: devuelve `(old_actualizado, new_actualizado)`.

    `old` tiene que estar activo. `new` puede estar propuesto o activo y queda
    activo. Los dos registros tienen que ser del mismo tipo.
    """
    _require(old, Status.ACTIVE, "supersede")
    if new.status not in (Status.PROPOSED, Status.ACTIVE):
        raise TransitionError(f"cannot use a {new.status} record ({new.id}) as the replacement")
    if old.id == new.id:
        raise TransitionError("a record cannot supersede itself")
    if old.type != new.type:
        raise TransitionError(f"type mismatch: {old.type} cannot be superseded by {new.type}")

    old_after = _change(old, now, status=Status.SUPERSEDED, superseded_by=new.id, valid_to=now)
    supersedes = new.supersedes if old.id in new.supersedes else [*new.supersedes, old.id]
    new_after = _change(new, now, status=Status.ACTIVE, supersedes=supersedes)
    return old_after, new_after


def _require(record: Record, expected: Status, operation: str) -> None:
    if record.status is not expected:
        raise TransitionError(f"cannot {operation} {record.id}: status is {record.status}, expected {expected}")


def _change(record: Record, now: datetime, **changes: object) -> Record:
    """Copia con cambios, validada otra vez (`model_copy` no valida)."""
    data = record.model_dump(by_alias=True)
    data.update(changes, updated_at=now)
    return Record.model_validate(data)
