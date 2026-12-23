"""Modelo de registro de conocimiento (§7.3 de la especificación).

Un registro es un archivo Markdown con frontmatter YAML. Aquí solo se define
el modelo y sus reglas; leer el archivo es trabajo de `anchor.store.records`.
"""

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    PlainValidator,
    model_validator,
)

from anchor.domain.ids import IdKind, RecordId

RECORD_SCHEMA = "anchor.record/1"

_TYPE_PATTERN = r"^[a-z]+(\.[a-z][a-z_]*)+$"
ACTOR_PATTERN = (
    r"^(human:[^:\s]+"
    r"|agent:[^:\s]+:\S+"
    r"|plugin:[^:\s]+"
    r"|importer:[^:\s]+)$"
)


def _to_record_id(value: object) -> RecordId:
    if isinstance(value, RecordId):
        return value
    if isinstance(value, str):
        return RecordId.parse(value)
    raise ValueError("expected an ID string such as 'dec_01J...'")


# Un RecordId que Pydantic sabe leer (desde texto) y escribir (como texto).
Id = Annotated[RecordId, PlainValidator(_to_record_id), PlainSerializer(str, return_type=str)]


class Status(StrEnum):
    PROPOSED = "proposed"
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    ARCHIVED = "archived"
    REJECTED = "rejected"


class TaskState(StrEnum):
    """Estado de trabajo de una tarea (FR-601), aparte de su ciclo de vida.

    `status` dice si se acordó que la tarea existe; `state`, cuánto se ha
    avanzado. `done_claimed` es lo más lejos que llega lo que declara un
    agente; `done_verified` necesita evidencia generada por ANCHOR (FR-602).
    """

    TODO = "todo"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    DONE_CLAIMED = "done_claimed"
    DONE_VERIFIED = "done_verified"


class Verification(StrEnum):
    UNVERIFIED = "unverified"
    DOCUMENTED = "documented"
    VERIFIED = "verified"
    DISPUTED = "disputed"


class _Frozen(BaseModel):
    """Base común: sin campos desconocidos y sin modificaciones tras crearse."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Provenance(_Frozen):
    actor: Annotated[str, Field(pattern=ACTOR_PATTERN)]
    session: Id | None = None
    source: str | None = None


class Link(_Frozen):
    type: Annotated[str, Field(pattern=r"^[a-z][a-z_]*$")]
    target: Annotated[str, Field(min_length=1)]


def expected_kind(record_type: str) -> IdKind:
    """Prefijo de ID que corresponde a un tipo de registro.

    `memory.decision` usa `dec`; el resto de `memory.*`, `mem`. Las demás
    familias tienen un prefijo propio.
    """
    family = record_type.split(".", 1)[0]
    if record_type == "memory.decision":
        return IdKind.DECISION
    kinds = {
        "memory": IdKind.MEMORY,
        "research": IdKind.RESEARCH,
        "policy": IdKind.POLICY,
        "task": IdKind.TASK,
        "checkpoint": IdKind.CHECKPOINT,
    }
    if family not in kinds:
        raise ValueError(f"unknown record family: {family!r}")
    return kinds[family]


class Record(_Frozen):
    """Un registro ya validado. El cuerpo Markdown va en `body`."""

    schema_: Annotated[Literal["anchor.record/1"], Field(alias="schema")]
    id: Id
    type: Annotated[str, Field(pattern=_TYPE_PATTERN)]
    title: Annotated[str, Field(min_length=1, max_length=200)]
    status: Status
    # Solo en tareas. Sin él, una tarea está en `todo` (los archivos anteriores
    # a FR-601 no lo tienen y se leen igual).
    state: TaskState | None = None
    verification: Verification = Verification.UNVERIFIED
    confidence: Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)] = 1.0
    importance: Annotated[int, Field(ge=1, le=5)] = 3
    category: str | None = None
    scope: list[str] = []
    provenance: Provenance
    valid_from: AwareDatetime | None = None
    valid_to: AwareDatetime | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    supersedes: list[Id] = []
    superseded_by: Id | None = None
    links: list[Link] = []
    body: str = ""

    @property
    def task_state(self) -> TaskState | None:
        """El estado de trabajo de una tarea (`todo` si no tiene); `None` si no es una tarea."""
        if not self.type.startswith("task."):
            return None
        return self.state or TaskState.TODO

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if self.id.kind != expected_kind(self.type):
            raise ValueError(
                f"id prefix {self.id.kind!s} does not match type {self.type!r} "
                f"(expected {expected_kind(self.type)!s})"
            )
        if self.state is not None and not self.type.startswith("task."):
            raise ValueError(f"state is only allowed on tasks, not on {self.type!r}")
        if self.updated_at < self.created_at:
            raise ValueError("updated_at is earlier than created_at")
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to is earlier than valid_from")
        if self.status is Status.SUPERSEDED and self.superseded_by is None:
            raise ValueError("a superseded record needs superseded_by")
        if self.superseded_by is not None and self.status is not Status.SUPERSEDED:
            raise ValueError("superseded_by is only allowed when status is superseded")
        if self.id in self.supersedes or self.id == self.superseded_by:
            raise ValueError("a record cannot supersede itself")
        return self
