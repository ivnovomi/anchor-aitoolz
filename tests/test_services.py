"""Pruebas del servicio de registros: archivos y eventos juntos."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from anchor.domain.event import EventKind
from anchor.domain.lifecycle import TransitionError
from anchor.domain.record import Status
from anchor.services.records import RecordNotFoundError, RecordService, Session
from anchor.store.doctor import run_doctor
from anchor.store.event_log import EventLog, content_hash
from anchor.store.project import init_project
from anchor.store.records import RecordFormatError, dump_record


class FakeClock:
    """Reloj que avanza un minuto en cada llamada: fechas distintas y predecibles."""

    def __init__(self) -> None:
        self.current = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.current += timedelta(minutes=1)
        return self.current


@pytest.fixture
def service(tmp_path: Path) -> RecordService:
    init_project(tmp_path)
    return RecordService(tmp_path, Session.start("human:owner"), clock=FakeClock())


def test_propose_writes_file_and_event(service: RecordService) -> None:
    record = service.propose(record_type="memory.decision", title="Usar uv", body="Porque sí.\n")

    assert record.status is Status.PROPOSED
    assert record.provenance.session == service.session.id
    assert service.get(record.id) == record

    events, bad = service.events.read_all()
    assert bad == []
    assert [e.kind for e in events] == [EventKind.RECORD_PROPOSED]
    assert events[0].data["before_hash"] is None
    assert events[0].data["after_hash"] == content_hash(dump_record(record))


def test_full_lifecycle_keeps_history(service: RecordService) -> None:
    old = service.propose(record_type="memory.decision", title="Python 3.12-3.14")
    service.accept(old.id, reason="D3 inicial")
    new = service.propose(record_type="memory.decision", title="Python 3.12-3.15")
    service.supersede(old.id, new.id, reason="PyYAML y mcp ya soportan 3.15")

    assert service.get(old.id).status is Status.SUPERSEDED
    assert service.get(new.id).supersedes == [old.id]
    assert run_doctor(service.store.root).findings == []

    events, _ = service.events.read_all()
    assert [e.kind for e in events] == [
        EventKind.RECORD_PROPOSED,
        EventKind.RECORD_ACCEPTED,
        EventKind.RECORD_PROPOSED,
        EventKind.RECORD_SUPERSEDED,
        EventKind.RECORD_SUPERSEDED,
    ]
    # La cadena de hashes encaja: el "antes" de cada cambio es el "después" del anterior.
    accepted, superseded_old = events[1], events[3]
    assert accepted.data["before_hash"] == events[0].data["after_hash"]
    assert superseded_old.data["before_hash"] == accepted.data["after_hash"]
    assert superseded_old.data["reason"] == "PyYAML y mcp ya soportan 3.15"


def test_one_session_one_event_file(service: RecordService) -> None:
    service.propose(record_type="task.item", title="a")
    service.propose(record_type="task.item", title="b")

    files = list(service.events.base.rglob("*.jsonl"))

    assert [f.name for f in files] == [f"{service.session.id}.jsonl"]
    assert files[0].parent.name == "2026-12"


def test_failed_rule_writes_nothing(service: RecordService) -> None:
    record = service.propose(record_type="memory.decision", title="x")
    before = service.events.read_all()[0]

    with pytest.raises(TransitionError):
        service.archive(record.id)  # está propuesto, no activo

    assert service.events.read_all()[0] == before
    assert service.get(record.id).status is Status.PROPOSED


def test_propose_validation(service: RecordService) -> None:
    with pytest.raises(RecordFormatError, match="unknown record family"):
        service.propose(record_type="nada.raro", title="x")
    with pytest.raises(RecordFormatError, match="title"):
        service.propose(record_type="task.item", title="")
    assert list(service.events.base.rglob("*.jsonl")) == []


def test_unknown_id(service: RecordService) -> None:
    from helpers import make_id

    with pytest.raises(RecordNotFoundError):
        service.accept(make_id(n=7))


def test_event_log_reports_bad_lines(tmp_path: Path) -> None:
    init_project(tmp_path)
    log = EventLog(tmp_path)
    bad_file = log.base / "2026-12" / "ses_roto.jsonl"
    bad_file.parent.mkdir(parents=True)
    bad_file.write_text('{"no": "es un evento"}\nno es json\n', encoding="utf-8")

    events, bad = log.read_all()

    assert events == []
    assert [b.line for b in bad] == [1, 2]


def test_writes_keep_an_existing_index_fresh(service: RecordService) -> None:
    service.propose(record_type="task.item", title="sin índice todavía")
    assert not service.index.path.exists()  # no se crea solo

    service.index.sync()
    record = service.propose(record_type="memory.decision", title="Usar zanahorias")

    assert service.index.status().fresh
    assert [h.id for h in service.index.search("zanahorias").hits] == [str(record.id)]
