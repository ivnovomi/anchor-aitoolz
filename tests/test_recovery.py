"""Pruebas de recover y checkpoint, con un repositorio Git de verdad."""

import json
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from helpers import make_record

from anchor.domain.event import EventKind
from anchor.interfaces.cli import EXIT_OK, main
from anchor.recovery.report import checkpoint_content, gather, recover_json, render_recover
from anchor.services.records import RecordService, Session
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


def test_recover_without_git_or_checkpoint(project: Path) -> None:
    text = render_recover(gather(project), NOW)

    assert "Git: not a Git repository" in text
    assert "Last checkpoint: none yet" in text
    assert "Decisions in force (0)" in text and "none accepted yet" in text


def test_recover_shows_what_rules(project: Path) -> None:
    svc = service(project)
    decision = svc.propose(record_type="memory.decision", title="Usar uv", importance=5)
    svc.accept(decision.id)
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
