"""Eventos: el historial de todo lo que cambia (§7.5, NFR-04).

Un evento dice quién (`actor`), cuándo (`ts`), en qué sesión, qué tipo de
cambio (`kind`) y sobre qué registro (`subject`). En `data` van los detalles:
como mínimo, el hash del archivo antes y después del cambio.
"""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue

from anchor.domain.ids import IdKind, RecordId
from anchor.domain.record import ACTOR_PATTERN, Id

EVENT_SCHEMA = "anchor.event/1"


class EventKind(StrEnum):
    """Tipos iniciales de la especificación."""

    SESSION_STARTED = "session.started"
    SESSION_ENDED = "session.ended"
    RECORD_PROPOSED = "record.proposed"
    RECORD_ACCEPTED = "record.accepted"
    RECORD_REJECTED = "record.rejected"
    RECORD_SUPERSEDED = "record.superseded"
    RECORD_ARCHIVED = "record.archived"
    RECORD_EDITED_EXTERNALLY = "record.edited_externally"
    GUARD_DECISION = "guard.decision"
    GUARD_INTEGRITY_VIOLATION = "guard.integrity_violation"
    CONTEXT_DELIVERED = "context.delivered"
    CHECKPOINT_CREATED = "checkpoint.created"
    TASK_TRANSITION = "task.transition"
    VERIFICATION_RUN = "verification.run"


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_: Annotated[Literal["anchor.event/1"], Field(alias="schema")] = EVENT_SCHEMA
    id: Id
    ts: AwareDatetime
    session: Id
    actor: Annotated[str, Field(pattern=ACTOR_PATTERN)]
    kind: EventKind
    subject: Id | None = None
    data: dict[str, JsonValue] = {}

    @classmethod
    def new(
        cls,
        *,
        kind: EventKind,
        actor: str,
        session: RecordId,
        subject: RecordId | None = None,
        data: dict[str, JsonValue] | None = None,
        now: datetime | None = None,
    ) -> "Event":
        ts = now or datetime.now(UTC)
        return cls(
            id=RecordId.new(IdKind.EVENT),
            ts=ts,
            session=session,
            actor=actor,
            kind=kind,
            subject=subject,
            data=data or {},
        )
