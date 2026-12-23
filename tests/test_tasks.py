"""Estados de trabajo de las tareas (FR-601): el agente avanza, el humano cierra."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from anchor.domain import lifecycle
from anchor.domain.event import EventKind
from anchor.domain.lifecycle import TransitionError
from anchor.domain.record import Record, Status, TaskState
from anchor.interfaces.cli import main
from anchor.recovery.report import gather, render_recover
from anchor.services.records import RecordService, Session
from anchor.store.event_log import EventLog
from anchor.store.project import init_project
from anchor.store.records import dump_record, parse_record

NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
AGENT = "agent:claude-code:test-model"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    init_project(tmp_path)
    return tmp_path


def service(root: Path, actor: str = AGENT) -> RecordService:
    return RecordService(root, Session.start(actor))


def new_task(root: Path, title: str = "Escribir la guía") -> Record:
    return service(root, "human:owner").propose(record_type="task.item", title=title)


# --- modelo ---------------------------------------------------------------------


def test_a_task_without_state_is_todo_and_keeps_its_bytes(project: Path) -> None:
    task = new_task(project)

    assert task.state is None and task.task_state is TaskState.TODO
    assert "state:" not in dump_record(task)  # los archivos anteriores a FR-601 no cambian


def test_only_tasks_have_a_state(project: Path) -> None:
    decision = service(project).propose(record_type="memory.decision", title="Usar ruff")
    data = decision.model_dump(by_alias=True) | {"state": "todo"}

    with pytest.raises(ValueError, match="only allowed on tasks"):
        Record.model_validate(data)
    assert decision.task_state is None


def test_state_round_trips_through_the_file(project: Path) -> None:
    task = service(project).move_task(new_task(project).id, TaskState.IN_PROGRESS)

    assert parse_record(dump_record(task)).task_state is TaskState.IN_PROGRESS


# --- reglas ---------------------------------------------------------------------


def test_a_claim_cannot_reach_verified(project: Path) -> None:
    with pytest.raises(TransitionError, match="evidence"):
        lifecycle.move_task(new_task(project), TaskState.DONE_VERIFIED, NOW)


def test_closing_needs_the_task_to_be_done(project: Path) -> None:
    with pytest.raises(TransitionError, match="not done"):
        lifecycle.close_task(new_task(project), NOW)


def test_moves_are_only_for_open_tasks(project: Path) -> None:
    owner = service(project, "human:owner")
    decision = owner.propose(record_type="memory.decision", title="Usar ruff")
    with pytest.raises(TransitionError, match="not a task"):
        owner.move_task(decision.id, TaskState.IN_PROGRESS)

    task = owner.move_task(new_task(project).id, TaskState.DONE_CLAIMED)
    owner.close_task(task.id)
    with pytest.raises(TransitionError, match="archived"):
        owner.move_task(task.id, TaskState.IN_PROGRESS)


# --- servicio: el agente avanza, el humano cierra ------------------------------


def test_agent_marks_done_and_only_a_human_closes(project: Path) -> None:
    task = new_task(project)
    agent = service(project)
    agent.move_task(task.id, TaskState.IN_PROGRESS)
    done = agent.move_task(task.id, TaskState.DONE_CLAIMED, reason="tests pasan")

    assert done.status is Status.PROPOSED and done.task_state is TaskState.DONE_CLAIMED
    with pytest.raises(TransitionError, match="only a human"):
        agent.close_task(task.id)

    closed = service(project, "human:owner").close_task(task.id, reason="Confirmado por el usuario")
    assert closed.status is Status.ARCHIVED and closed.task_state is TaskState.DONE_CLAIMED

    events, _ = EventLog(project).read_all()
    moves = [e for e in events if e.kind is EventKind.TASK_TRANSITION]
    assert [e.data["state"] for e in moves] == ["in_progress", "done_claimed"]
    assert moves[-1].actor == AGENT and moves[-1].data["reason"] == "tests pasan"
    assert events[-1].kind is EventKind.RECORD_ARCHIVED and events[-1].actor == "human:owner"


# --- recover y revisión ---------------------------------------------------------


def test_recover_shows_progress_and_counts_done_tasks_for_review(project: Path) -> None:
    owner = service(project, "human:owner")
    started, done = new_task(project, "Empezada"), new_task(project, "Terminada")
    owner.accept(started.id)
    owner.accept(done.id)
    owner.move_task(started.id, TaskState.IN_PROGRESS)
    owner.move_task(done.id, TaskState.DONE_CLAIMED)

    state = gather(project)
    text = render_recover(state, NOW)

    assert state.awaiting_review == 1  # solo la terminada espera al humano
    assert "in progress       Empezada" in text and "done, unverified  Terminada" in text
    assert "+ 1 of the tasks above (proposed, or done to confirm): 1 in all" in text


def test_closed_tasks_leave_the_open_list(project: Path) -> None:
    owner = service(project, "human:owner")
    task = owner.move_task(new_task(project).id, TaskState.DONE_CLAIMED)
    owner.close_task(task.id)

    state = gather(project)
    assert state.tasks == [] and state.awaiting_review == 0


def test_cli_task_and_review(project: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    task = new_task(project)
    service(project, "human:owner").accept(task.id)
    monkeypatch.setenv("ANCHOR_ACTOR", AGENT)

    assert main(["task", str(task.id), "done", "--project", str(project), "--reason", "hecho"]) == 0
    assert main(["task", str(task.id), "close", "--project", str(project)]) == 1
    assert "only a human" in capsys.readouterr().err

    assert main(["review", "--json", "--project", str(project)]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows == [{"id": str(task.id), "status": "active", "type": "task.item",
                     "title": "Escribir la guía", "state": "done_claimed"}]

    assert main(["task", str(task.id), "close", "--actor", "human:owner", "--project", str(project)]) == 0
    assert "archived" in capsys.readouterr().out
    assert main(["review", "--json", "--project", str(project)]) == 0
    assert json.loads(capsys.readouterr().out) == []
