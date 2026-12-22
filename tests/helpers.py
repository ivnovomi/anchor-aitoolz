"""Utilidades compartidas por los tests."""

from anchor.domain.ids import IdKind, RecordId, new_ulid
from anchor.domain.record import Record, expected_kind


def make_id(kind: IdKind = IdKind.DECISION, n: int = 0) -> RecordId:
    """ID determinista: el mismo `n` da siempre el mismo ID."""
    return RecordId(ulid=new_ulid(timestamp_ms=1_700_000_000_000 + n, randomness=n), kind=kind)


def make_record(record_type: str = "memory.decision", n: int = 0, **fields: object) -> Record:
    """Registro válido mínimo; `fields` sobrescribe lo que haga falta."""
    data: dict[str, object] = {
        "schema": "anchor.record/1",
        "id": make_id(expected_kind(record_type), n),
        "type": record_type,
        "title": f"Registro {n}",
        "status": "active",
        "provenance": {"actor": "human:owner"},
        "created_at": "2026-12-22T00:00:00Z",
        "updated_at": "2026-12-22T00:00:00Z",
    }
    data.update(fields)
    return Record.model_validate(data)
