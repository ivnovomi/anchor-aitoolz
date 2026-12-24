"""Pruebas de recover y checkpoint, con un repositorio Git de verdad."""

import json
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from helpers import make_record

from anchor.domain.event import Event, EventKind
from anchor.domain.record import Status
from anchor.interfaces.cli import EXIT_OK, main
from anchor.recovery.report import checkpoint_content, gather, recover_json, render_recover
from anchor.services.records import RecordService, Session
from anchor.store.event_log import EventLog
from anchor.store.project import init_project
from anchor.store.record_store import RecordStore

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    init_project(tmp_path)
    return tmp_path


@pytest.fixture
def repo(project: Path) -> Path:
    git(project, "init", "-q", "-b", "main")
    git(project, "config", "user.email", "test@example.com")
    git(project, "config", "user.name", "Test")
    git(project, "config", "commit.gpgsign", "false")
    (project / "app.py").write_text("print('hola')\n", encoding="utf-8")
    git(project, "add", ".")
    git(project, "commit", "-q", "-m", "first commit")
    return project


def service(root: Path) -> RecordService:
    return RecordService(root, Session.start("agent:claude-code:test-model"))


def human(root: Path) -> RecordService:
    """Aceptar es cosa del humano: una decisión aceptada por un agente sale
    aparte, como no confirmada (dec_01MAJFT5ADFHBG1K1D0Y7RW3DR)."""
    return RecordService(root, Session.start("human:owner"))


def test_recover_without_git_or_checkpoint(project: Path) -> None:
    text = render_recover(gather(project), NOW)

    assert "Git: not a Git repository" in text
    assert "Last checkpoint: none yet" in text
    assert "Decisions in force (0)" in text and "none accepted yet" in text


def test_recover_shows_what_rules(project: Path) -> None:
    svc = service(project)
    decision = svc.propose(record_type="memory.decision", title="Usar uv", importance=5)
    human(project).accept(decision.id)
    svc.propose(record_type="memory.decision", title="Usar Rust")
    svc.propose(record_type="task.item", title="Escribir el README")

    state = gather(project)
    text = render_recover(state, NOW)

    assert [r.title for r in state.decisions] == ["Usar uv"]
    assert [r.title for r in state.proposals] == ["Usar Rust"]
    assert [r.title for r in state.tasks] == ["Escribir el README"]
    assert "Decisions in force (1)" in text and "Waiting for human review (1)" in text


@needs_git
def test_checkpoint_then_changes_since(repo: Path) -> None:
    svc = service(repo)
    title, body, data = checkpoint_content(gather(repo), "Terminé el login.\nFalta el logout.")
    checkpoint = svc.record_checkpoint(title=title, body=body, data=data)

    assert checkpoint.title == "Terminé el login."
    assert "## Agent summary (unverified)" in checkpoint.body and "> Falta el logout." in checkpoint.body
    assert data["git_head"] is not None

    (repo / "app.py").write_text("print('adiós')\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "second commit")
    svc.propose(record_type="memory.decision", title="Algo nuevo")

    state = gather(repo)
    text = render_recover(state, datetime.now(UTC))

    assert state.checkpoint is not None and str(state.checkpoint.event.subject) == str(checkpoint.id)
    assert [c.subject for c in state.commits] == ["second commit"]
    assert [e.kind for e in state.events_since] == [EventKind.RECORD_PROPOSED]
    assert "Since the last checkpoint" in text and "second commit" in text and "Terminé el login." in text


@needs_git
def test_rewritten_history_is_reported(repo: Path) -> None:
    svc = service(repo)
    state = gather(repo)
    title, body, data = checkpoint_content(state, None)
    svc.record_checkpoint(title=title, body=body, data={**data, "git_head": "0" * 40})

    text = render_recover(gather(repo), NOW)

    assert "no longer in this history" in text


def test_detects_records_changed_outside_anchor(project: Path) -> None:
    svc = service(project)
    record = svc.propose(record_type="memory.decision", title="Original")
    path = svc.store.path_for(record)
    path.write_text(path.read_text(encoding="utf-8").replace("Original", "Cambiado a mano"), encoding="utf-8")
    RecordStore(project).save(make_record(n=9, title="Creado a mano"))

    state = gather(project)

    assert {(c.record_id, c.kind) for c in state.external} == {
        (str(record.id), "edited"),
        (str(make_record(n=9).id), "created"),
    }
    assert "changed outside ANCHOR" in render_recover(state, NOW)


def test_report_fits_the_size_limit(project: Path) -> None:
    svc = service(project)
    for n in range(40):
        svc.propose(record_type="memory.decision", title=f"Propuesta número {n} con un título bastante largo")

    state = gather(project)
    full = render_recover(state, NOW, max_chars=100_000)
    small = render_recover(state, NOW, max_chars=1_500)

    assert "+30 more" in full  # sin límite estricto, 10 por sección
    assert len(small) <= 1_500 and "more" in small
    assert "Waiting for human review (40)" in small  # el total nunca se pierde


def test_ago() -> None:
    from anchor.recovery.report import _ago

    assert _ago(NOW - timedelta(seconds=30), NOW) == "just now"
    assert _ago(NOW - timedelta(minutes=5), NOW) == "5 min ago"
    assert _ago(NOW - timedelta(hours=3), NOW) == "3 h ago"
    assert _ago(NOW - timedelta(days=2), NOW) == "2 d ago"


@needs_git
def test_cli_checkpoint_and_recover(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    where = ["--project", str(repo), "--actor", "agent:claude-code:test-model"]

    assert main(["checkpoint", "--summary", "Fin de la sesión", *where]) == EXIT_OK
    assert capsys.readouterr().out.startswith("checkpoint  chk_")

    assert main(["recover", "--json", *where]) == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == "anchor.recover/1"
    assert payload["checkpoint"]["title"] == "Fin de la sesión"
    assert payload["git"]["branch"] == "main"

    assert main(["log", "--json", *where]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)[-1]["kind"] == "checkpoint.created"
    assert recover_json(gather(repo), NOW)["integrity"] == {"errors": 0, "warnings": 0}


# --- en vigor sin aceptación humana (dec_01MAJFT5ADFHBG1K1D0Y7RW3DR) -------------


def _section_lines(text: str, title: str) -> list[str]:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(title))
    end = next((i for i in range(start + 1, len(lines)) if not lines[i].startswith("  ")), len(lines))
    return lines[start:end]


def test_agent_accepted_decision_is_listed_apart(project: Path) -> None:
    agent = service(project)
    by_human = agent.propose(record_type="memory.decision", title="Usar uv", importance=5)
    human(project).accept(by_human.id)
    by_agent = agent.propose(record_type="memory.decision", title="Usar Rust", importance=4)
    agent.accept(by_agent.id)
    rule = agent.propose(record_type="policy.constraint", title="Sin red en los tests")
    agent.accept(rule.id)

    state = gather(project)
    text = render_recover(state, NOW)

    assert [u.record.title for u in state.unconfirmed] == ["Usar Rust", "Sin red en los tests"]
    assert [r.title for r in state.confirmed_decisions] == ["Usar uv"]
    assert state.confirmed_constraints == []
    # Fuera de "Decisions in force": ahí solo lo que aceptó un humano.
    in_force = _section_lines(text, "Decisions in force")
    assert in_force[0] == "Decisions in force (1)" and not any("Usar Rust" in line for line in in_force)
    assert "Constraints in force" not in text
    apart = _section_lines(text, "In force without a human acceptance")
    assert apart[0] == "In force without a human acceptance (2)"
    assert any("NOT confirmed by the user" in line and "ask the user" in line for line in apart)
    assert any(str(by_agent.id) in line and "accepted by agent:claude-code:test-model" in line for line in apart)
    assert any(str(rule.id) in line and "[constraint" in line for line in apart)


def test_human_accepted_decision_is_unchanged(project: Path) -> None:
    decision = service(project).propose(record_type="memory.decision", title="Usar uv")
    human(project).accept(decision.id)

    state = gather(project)
    text = render_recover(state, NOW)

    assert state.unconfirmed == []
    assert "Decisions in force (1)" in text and "without a human acceptance" not in text
    assert recover_json(state, NOW)["unconfirmed"] == []


def test_hand_written_active_decision_is_listed_once(project: Path) -> None:
    record = make_record("memory.decision", title="Escrita a mano", status="active")
    RecordStore(project).save(record)

    state = gather(project)
    text = render_recover(state, NOW)

    assert [(u.record.id, u.activated_by) for u in state.unconfirmed] == [(record.id, None)]
    assert "no acceptance recorded" in state.unconfirmed[0].why
    assert "changed outside ANCHOR" in state.unconfirmed[0].why
    # Sale entre las no confirmadas, no otra vez entre los cambios de fuera.
    assert text.count(str(record.id)) == 1
    assert "records changed outside ANCHOR" not in text
    # En JSON se mantiene la lista completa de cambios (no se rompe la clave).
    data = recover_json(state, NOW)
    assert [c["id"] for c in data["external_changes"]] == [str(record.id)]
    assert data["unconfirmed"][0]["activated_by"] is None and data["unconfirmed"][0]["changed_outside"] is True


def test_proposed_by_hand_flipped_to_active_counts_as_unconfirmed(project: Path) -> None:
    """Propuesta por ANCHOR, pero puesta en `active` editando el archivo."""
    record = service(project).propose(record_type="memory.decision", title="Me acepto sola")
    store = RecordStore(project)
    store.save(record.model_copy(update={"status": Status.ACTIVE}))

    state = gather(project)

    assert [u.record.id for u in state.unconfirmed] == [record.id]
    assert state.unconfirmed[0].activated_by is None


def test_supersede_chains(project: Path) -> None:
    agent, owner = service(project), human(project)
    first = agent.propose(record_type="memory.decision", title="v1")
    owner.accept(first.id)
    # El agente sustituye una decisión del humano por una nueva suya: la nueva no está confirmada.
    second = agent.propose(record_type="memory.decision", title="v2")
    agent.supersede(first.id, second.id)
    state = gather(project)
    assert [u.record.title for u in state.unconfirmed] == ["v2"]
    assert "accepted by agent:claude-code:test-model" in state.unconfirmed[0].why

    # El humano la sustituye por otra: la cadena vuelve a estar confirmada.
    third = agent.propose(record_type="memory.decision", title="v3")
    owner.supersede(second.id, third.id)
    state = gather(project)
    assert state.unconfirmed == [] and [r.title for r in state.confirmed_decisions] == ["v3"]

    # Sustituir con una ya aceptada por el humano no cambia quién la puso en vigor.
    fourth = agent.propose(record_type="memory.decision", title="v4")
    owner.accept(fourth.id)
    agent.supersede(third.id, fourth.id)
    state = gather(project)
    assert state.unconfirmed == [] and [r.title for r in state.confirmed_decisions] == ["v4"]


def test_recover_json_adds_unconfirmed_without_breaking_keys(project: Path) -> None:
    agent = service(project)
    mine = agent.propose(record_type="memory.decision", title="Usar uv")
    human(project).accept(mine.id)
    theirs = agent.propose(record_type="memory.decision", title="Usar Rust")
    agent.accept(theirs.id)

    data = recover_json(gather(project), NOW)

    assert {"schema", "git", "checkpoint", "commits", "external_changes", "constraints", "decisions",
            "tasks", "proposals", "integrity", "unconfirmed"} <= set(data)
    # "decisions" sigue con todas las activas, ahora con "human_accepted".
    assert {d["id"]: d["human_accepted"] for d in data["decisions"]} == {str(mine.id): True, str(theirs.id): False}
    assert data["unconfirmed"] == [{
        "id": str(theirs.id), "type": "memory.decision", "title": "Usar Rust",
        "activated_by": "agent:claude-code:test-model", "changed_outside": False,
        "why": "accepted by agent:claude-code:test-model, not by a human",
    }]
    json.dumps(data)


def test_activators_for_matches_the_full_reading(project: Path) -> None:
    """El atajo del hook (solo unos ids, sin leer todo con pydantic) da lo mismo."""
    from anchor.recovery.confirmation import activators, activators_for
    from anchor.store.event_log import EventLog

    agent, owner = service(project), human(project)
    records = []
    for n, who in enumerate((agent, owner, agent)):
        record = agent.propose(record_type="memory.decision", title=f"d{n}")
        who.accept(record.id)
        records.append(record)
    newer = agent.propose(record_type="memory.decision", title="d3")
    agent.supersede(records[1].id, newer.id)
    ids = [str(r.id) for r in (*records, newer)]

    full = activators(EventLog(project).read_all()[0])
    assert activators_for(project, ids) == {i: full[i] for i in ids}
    assert activators_for(project, []) == {}


def test_events_from_the_future_are_not_recent_activity(project: Path) -> None:
    """Un reloj mal puesto o una línea a mano con fecha futura (doctor ya la
    señala) no cuenta en "Since the last checkpoint"."""
    from anchor.domain.ids import IdKind, RecordId

    log = EventLog(project)
    session = RecordId.new(IdKind.SESSION)
    for ts in (NOW - timedelta(hours=1), NOW + timedelta(minutes=4), NOW + timedelta(days=30)):
        log.append(Event.new(kind=EventKind.SESSION_STARTED, actor="human:owner", session=session, now=ts))

    state = gather(project, NOW)

    assert len(state.events_since) == 2  # la de hace una hora y la de dentro de 4 minutos
    assert "2 ANCHOR events" in render_recover(state, NOW)
