"""Operaciones sobre registros: proponer, aceptar, rechazar, archivar, sustituir.

Cada operación:
1. carga los registros afectados y aplica la regla del dominio;
2. escribe los archivos de forma atómica;
3. añade un evento por registro cambiado, con el hash antes y después.

Si la regla falla, no se escribe nada.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import JsonValue, ValidationError

from anchor.domain import lifecycle
from anchor.domain.event import Event, EventKind
from anchor.domain.ids import IdKind, RecordId
from anchor.domain.record import Record, Status, TaskState, expected_kind
from anchor.index.sqlite_index import RecordIndex
from anchor.store.event_log import EventLog, content_hash
from anchor.store.record_store import RecordStore, read_record_text
from anchor.store.records import RecordFormatError, describe_validation_error, dump_record, parse_record


class RecordNotFoundError(LookupError):
    """No hay ningún archivo con ese id en `.anchor/records/`."""


@dataclass(frozen=True)
class Session:
    """Quién actúa y en qué sesión. Todos los eventos de un `Session` van juntos."""

    actor: str
    id: RecordId

    @classmethod
    def start(cls, actor: str, session_id: str | None = None) -> "Session":
        record_id = RecordId.parse(session_id) if session_id else RecordId.new(IdKind.SESSION)
        if record_id.kind is not IdKind.SESSION:
            raise ValueError(f"session id must start with 'ses_': {session_id}")
        return cls(actor=actor, id=record_id)


class RecordService:
    def __init__(self, root: Path, session: Session, clock: Callable[[], datetime] | None = None) -> None:
        self.store = RecordStore(root)
        self.events = EventLog(root)
        self.index = RecordIndex(root)
        self.session = session
        self._clock = clock or (lambda: datetime.now(UTC))

    # --- Lectura --------------------------------------------------------------

    def get(self, record_id: RecordId) -> Record:
        return parse_record(read_record_text(self.find_path(record_id)))

    def find_path(self, record_id: RecordId) -> Path:
        matches = sorted(self.store.base.rglob(f"{record_id}.md"))
        if not matches:
            raise RecordNotFoundError(f"no record with id {record_id}")
        return matches[0]

    # --- Operaciones ----------------------------------------------------------

    def propose(
        self,
        *,
        record_type: str,
        title: str,
        body: str = "",
        category: str | None = None,
        scope: list[str] | None = None,
        importance: int = 3,
        source: str | None = None,
    ) -> Record:
        """Crea un registro nuevo en estado `proposed` (FR-204)."""
        now = self._now()
        record = self._new_record(
            record_type=record_type, title=title, body=body, status=Status.PROPOSED, now=now,
            category=category, scope=scope, importance=importance, source=source,
        )
        self._write([(None, record)], EventKind.RECORD_PROPOSED, now)
        return record

    def record_checkpoint(self, *, title: str, body: str, data: dict[str, JsonValue]) -> Record:
        """Guarda un checkpoint (FR-701). Nace activo: no es una opinión que
        revisar, sino una foto del estado generada por ANCHOR. `data` va en el
        evento `checkpoint.created` (commit de Git, etc.) para que `recover`
        sepa desde dónde comparar."""
        now = self._now()
        record = self._new_record(
            record_type="checkpoint.session", title=title, body=body, status=Status.ACTIVE, now=now,
            category="checkpoint",
        )
        self._write([(None, record)], EventKind.CHECKPOINT_CREATED, now, extra=data)
        return record

    def _new_record(
        self,
        *,
        record_type: str,
        title: str,
        body: str,
        status: Status,
        now: datetime,
        category: str | None = None,
        scope: list[str] | None = None,
        importance: int = 3,
        source: str | None = None,
    ) -> Record:
        try:
            kind = expected_kind(record_type)
        except ValueError as error:
            raise RecordFormatError([str(error)]) from None
        try:
            record = Record.model_validate(
                {
                    "schema": "anchor.record/1",
                    "id": RecordId.new(kind),
                    "type": record_type,
                    "title": title,
                    "status": status,
                    "importance": importance,
                    "category": category,
                    "scope": scope or [],
                    "provenance": {"actor": self.session.actor, "session": self.session.id, "source": source},
                    "created_at": now,
                    "updated_at": now,
                    "body": body,
                }
            )
        except ValidationError as error:
            raise RecordFormatError(describe_validation_error(error)) from None
        return record

    def accept(self, record_id: RecordId, reason: str | None = None) -> Record:
        return self._transition(record_id, lifecycle.accept, EventKind.RECORD_ACCEPTED, reason)

    def reject(self, record_id: RecordId, reason: str | None = None) -> Record:
        return self._transition(record_id, lifecycle.reject, EventKind.RECORD_REJECTED, reason)

    def archive(self, record_id: RecordId, reason: str | None = None) -> Record:
        return self._transition(record_id, lifecycle.archive, EventKind.RECORD_ARCHIVED, reason)

    def move_task(self, record_id: RecordId, state: TaskState, reason: str | None = None) -> Record:
        """Cambia el estado de trabajo de una tarea (FR-601). Lo puede hacer un agente:
        como mucho llega a `done_claimed`, que no cierra nada."""
        return self._transition(
            record_id, lambda record, now: lifecycle.move_task(record, state, now), EventKind.TASK_TRANSITION, reason
        )

    def close_task(self, record_id: RecordId, reason: str | None = None) -> Record:
        """Confirma que una tarea está hecha y la archiva. Solo un humano: lo que
        declara un agente se queda en `done_claimed` hasta que alguien lo confirme."""
        if not self.session.actor.startswith("human:"):
            raise lifecycle.TransitionError(
                f"only a human can close a task ({self.session.actor} can mark it done; the user confirms)"
            )
        return self._transition(record_id, lifecycle.close_task, EventKind.RECORD_ARCHIVED, reason)

    def supersede(self, old_id: RecordId, new_id: RecordId, reason: str | None = None) -> tuple[Record, Record]:
        now = self._now()
        old, new = self.get(old_id), self.get(new_id)
        old_after, new_after = lifecycle.supersede(old, new, now)
        changes = [(old, old_after), (new, new_after)]
        self._write(changes, EventKind.RECORD_SUPERSEDED, now, reason)
        return old_after, new_after

    def log_event(self, kind: EventKind, data: dict[str, JsonValue]) -> None:
        """Un evento sin registro cambiado (por ejemplo `context.delivered`, FR-404)."""
        self.events.append(
            Event.new(kind=kind, actor=self.session.actor, session=self.session.id, data=data, now=self._now())
        )

    # --- Internos -------------------------------------------------------------

    def _transition(
        self,
        record_id: RecordId,
        rule: Callable[[Record, datetime], Record],
        kind: EventKind,
        reason: str | None,
    ) -> Record:
        now = self._now()
        before = self.get(record_id)
        after = rule(before, now)
        self._write([(before, after)], kind, now, reason)
        return after

    def _write(
        self,
        changes: list[tuple[Record | None, Record]],
        kind: EventKind,
        now: datetime,
        reason: str | None = None,
        extra: dict[str, JsonValue] | None = None,
    ) -> None:
        for before, after in changes:
            path = self.store.path_for(after)
            before_text = read_record_text(path) if before is not None and path.exists() else None
            self.store.save(after)
            data: dict[str, JsonValue] = {
                "before_hash": content_hash(before_text),
                "after_hash": content_hash(dump_record(after)),
                "status": str(after.status),
            }
            if after.state is not None:
                data["state"] = str(after.state)
            if reason:
                data["reason"] = reason
            data.update(extra or {})
            event = Event.new(
                kind=kind, actor=self.session.actor, session=self.session.id, subject=after.id, data=data, now=now
            )
            self.events.append(event)
        # El índice es una caché: si existe, se mantiene al día (solo lee lo que cambió).
        if self.index.path.exists():
            self.index.sync()

    def _now(self) -> datetime:
        return self._clock()
