"""Pruebas de la lectura y validación de registros."""

from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from anchor.domain.ids import IdKind, RecordId
from anchor.domain.record import Status, Verification, expected_kind
from anchor.store.records import RecordFormatError, dump_record, parse_record

DEC_ID = "dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1"
SES_ID = "ses_01JFX8Q2W3E4R5T6Y7V8J9K0P2"
OTHER_DEC_ID = "dec_01JFX8Q2W3E4R5T6Y7V8J9K0P3"

VALID_RECORD = f"""\
---
schema: anchor.record/1
id: {DEC_ID}
type: memory.decision
title: Texto plano como fuente de verdad
status: active
verification: documented
confidence: 1.0
importance: 5
category: architecture
scope: ["code:.anchor/**", "code:src/anchor/store/**"]
provenance:
  actor: human:owner
  session: {SES_ID}
  source: docs/decisions/ADR-0001-knowledge-source-of-truth.md
valid_from: 2026-12-22T00:00:00Z
valid_to: null
created_at: 2026-12-22T15:40:00Z
updated_at: 2026-12-22T15:40:00Z
supersedes: []
superseded_by: null
links: [{{type: constrains, target: "code:src/anchor/store"}}]
---
# Decisión

Los archivos de `.anchor/` son la fuente de verdad.
"""


def with_changes(**changes: str | None) -> str:
    """Copia de VALID_RECORD con campos del frontmatter cambiados.

    Un valor de texto sustituye la línea (o la añade si el campo no existía);
    `None` la quita.
    """
    lines = []
    pending = dict(changes)
    for line in VALID_RECORD.split("\n"):
        key = line.split(":", 1)[0]
        if key in pending:
            value = pending.pop(key)
            if value is not None:
                lines.append(f"{key}: {value}")
        elif line == "---" and lines:  # cierre del frontmatter: añade los campos nuevos
            lines.extend(f"{k}: {v}" for k, v in pending.items() if v is not None)
            pending.clear()
            lines.append(line)
        else:
            lines.append(line)
    return "\n".join(lines)


# --- Registro válido --------------------------------------------------------


def test_parses_valid_record_with_real_types() -> None:
    record = parse_record(VALID_RECORD)

    assert record.id == RecordId.parse(DEC_ID)
    assert record.status is Status.ACTIVE
    assert record.verification is Verification.DOCUMENTED
    assert record.confidence == 1.0
    assert record.importance == 5
    assert record.created_at == datetime(2026, 12, 22, 15, 40, tzinfo=UTC)
    assert record.valid_to is None
    assert record.provenance.session == RecordId.parse(SES_ID)
    assert record.links[0].type == "constrains"
    assert record.body == "# Decisión\n\nLos archivos de `.anchor/` son la fuente de verdad.\n"


def test_optional_fields_have_defaults() -> None:
    optional = ["verification", "confidence", "importance", "category", "scope",
                "valid_from", "valid_to", "supersedes", "superseded_by", "links"]
    text = with_changes(**dict.fromkeys(optional))

    record = parse_record(text)

    assert record.verification is Verification.UNVERIFIED
    assert record.confidence == 1.0
    assert record.importance == 3
    assert record.category is None
    assert record.scope == []
    assert record.links == []


def test_records_are_immutable() -> None:
    record = parse_record(VALID_RECORD)

    with pytest.raises(ValidationError):
        record.title = "otro"  # type: ignore[misc]


def test_json_dump_uses_text_ids_and_schema_alias() -> None:
    data = parse_record(VALID_RECORD).model_dump(mode="json", by_alias=True)

    assert data["schema"] == "anchor.record/1"
    assert data["id"] == DEC_ID
    assert data["provenance"]["session"] == SES_ID


# --- Registros inválidos ----------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"schema": "anchor.record/2"}, "schema"),
        ({"id": "dec_no-es-un-ulid"}, "id"),
        ({"id": "tsk_01JFX8Q2W3E4R5T6Y7V8J9K0P1"}, "does not match type"),
        ({"type": "Memory.Decision"}, "type"),
        ({"type": "unknown.thing"}, "unknown record family"),
        ({"title": "''"}, "title"),
        ({"status": "done"}, "status"),
        ({"confidence": "1.5"}, "confidence"),
        ({"confidence": "nan"}, "confidence"),
        ({"importance": "0"}, "importance"),
        ({"created_at": "2026-12-22T15:40:00"}, "created_at"),  # sin zona horaria
        ({"updated_at": "2026-12-21T00:00:00Z"}, "earlier than created_at"),
        ({"valid_to": "2026-01-01T00:00:00Z"}, "valid_to is earlier"),
        ({"status": "superseded"}, "needs superseded_by"),
        ({"superseded_by": OTHER_DEC_ID}, "only allowed when status is superseded"),
        ({"supersedes": f"[{DEC_ID}]"}, "cannot supersede itself"),
        ({"surprise": "1"}, "surprise"),  # campo desconocido
        ({"title": None}, "title"),  # falta un campo obligatorio
        ({"body": "x"}, "reserved"),
    ],
)
def test_rejects_invalid_records(changes: dict[str, str], reason: str) -> None:
    text = with_changes(**changes)

    with pytest.raises(RecordFormatError, match=reason):
        parse_record(text)


@pytest.mark.parametrize(
    "actor",
    ["human:", "human:a:b", "robot:x", "agent:claude-code", "agent:claude-code:", "plugin:a b"],
)
def test_rejects_malformed_actor(actor: str) -> None:
    text = VALID_RECORD.replace("actor: human:owner", f"actor: '{actor}'")

    with pytest.raises(RecordFormatError, match="provenance.actor"):
        parse_record(text)


@pytest.mark.parametrize(
    "actor",
    ["human:owner", "agent:claude-code:claude-opus-5-5", "plugin:graphify", "importer:graphify"],
)
def test_accepts_valid_actors(actor: str) -> None:
    text = VALID_RECORD.replace("actor: human:owner", f"actor: {actor}")

    assert parse_record(text).provenance.actor == actor


def test_frontmatter_and_yaml_errors_become_record_errors() -> None:
    with pytest.raises(RecordFormatError, match="must start"):
        parse_record("sin frontmatter")
    with pytest.raises(RecordFormatError, match="anchors"):
        parse_record("---\na: &x 1\n---\n")


def test_error_lists_every_problem() -> None:
    text = with_changes(status="done", importance="9")

    with pytest.raises(RecordFormatError) as excinfo:
        parse_record(text)

    message = str(excinfo.value)
    assert "status" in message
    assert "importance" in message


# --- Prefijos por tipo -------------------------------------------------------


@pytest.mark.parametrize(
    ("record_type", "kind"),
    [
        ("memory.decision", IdKind.DECISION),
        ("memory.fact", IdKind.MEMORY),
        ("research.source", IdKind.RESEARCH),
        ("policy.rule", IdKind.POLICY),
        ("task.item", IdKind.TASK),
        ("checkpoint.session", IdKind.CHECKPOINT),
    ],
)
def test_expected_kind(record_type: str, kind: IdKind) -> None:
    assert expected_kind(record_type) is kind


# --- Escritura --------------------------------------------------------------


def test_dump_then_parse_gives_same_record() -> None:
    record = parse_record(VALID_RECORD)

    assert parse_record(dump_record(record)) == record


def test_dump_is_canonical() -> None:
    """Dos registros iguales escritos de forma distinta dan el mismo texto."""
    reordered = VALID_RECORD.replace("status: active\n", "").replace(
        "importance: 5\n", "importance: 5\nstatus: 'active'\n"
    )

    assert dump_record(parse_record(reordered)) == dump_record(parse_record(VALID_RECORD))


def test_dump_writes_every_field_in_model_order() -> None:
    text = dump_record(parse_record(VALID_RECORD))

    keys = [line.split(":")[0] for line in text.split("---")[1].strip().split("\n")]
    top_level = [k for k in keys if not k.startswith(" ")]
    assert top_level == [
        "schema", "id", "type", "title", "status", "verification", "confidence",
        "importance", "category", "scope", "provenance", "valid_from", "valid_to",
        "created_at", "updated_at", "supersedes", "superseded_by", "links",
    ]


# Títulos: texto imprimible. Cuerpos: cualquier texto salvo "\r", porque al
# leer se normaliza CRLF a LF (frontmatter.py) y no volvería igual.
printable = st.text(st.characters(codec="utf-8", exclude_categories=["Cs", "Cc"]), min_size=1, max_size=50)


bodies = st.text(st.characters(codec="utf-8", exclude_categories=["Cs"], exclude_characters="\r"))


@given(title=printable.filter(lambda t: len(t) <= 200), body=bodies)
def test_any_title_and_body_survive_a_roundtrip(title: str, body: str) -> None:
    record = parse_record(VALID_RECORD).model_copy(update={"title": title, "body": body})

    assert parse_record(dump_record(record)) == record
