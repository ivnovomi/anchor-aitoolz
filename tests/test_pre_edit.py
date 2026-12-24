"""Pruebas del hook previo a editar (PreToolUse de Claude Code)."""

import json
import os
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from anchor.adapters.claude_code import pre_tool_use
from anchor.domain.event import EventKind
from anchor.services.records import RecordService, Session
from anchor.store.event_log import EventLog
from anchor.store.project import init_project

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "anchor"
NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
BASH = shutil.which("bash")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proyecto"
    root.mkdir()
    init_project(root)
    return root


def decision(root: Path, title: str, *, scope: list[str] | None = None, accept: bool = True, body: str = "") -> str:
    service = RecordService(root, Session.start("human:owner"))
    record = service.propose(record_type="memory.decision", title=title, scope=scope, body=body)
    if accept:
        service.accept(record.id)
    return str(record.id)


def edit(root: Path, file: str, tool: str = "Edit") -> str:
    return json.dumps({
        "session_id": "s-1", "cwd": str(root), "hook_event_name": "PreToolUse", "tool_name": tool,
        "tool_input": {"file_path": str(root / file), "old_string": "a", "new_string": "b"},
    })


MARKED = {"ANCHOR_PRE_EDIT_MARKED": "1"}


def context(output: str) -> str:
    """Solo informa: sin `permissionDecision`."""
    payload = json.loads(output)
    assert set(payload) == {"hookSpecificOutput"}
    assert set(payload["hookSpecificOutput"]) == {"hookEventName", "additionalContext"}
    assert payload["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
    return payload["hookSpecificOutput"]["additionalContext"]


def paused(output: str) -> str:
    """Rechaza esta edición una vez, con el motivo. Nunca aprueba."""
    payload = json.loads(output)["hookSpecificOutput"]
    assert payload["hookEventName"] == "PreToolUse"
    assert payload["permissionDecision"] == "deny"
    assert "additionalContext" not in payload
    return payload["permissionDecisionReason"]


def test_scoped_decision_is_told_before_editing(project: Path) -> None:
    record = decision(project, "Escritura atómica", scope=["code:src/store/**"], body="Siempre con os.replace.")

    text = context(pre_tool_use(edit(project, "src/store/files.py"), {}, NOW))

    assert record in text and "Escritura atómica" in text and "Siempre con os.replace." in text
    assert "src/store/files.py" in text and "binding" in text


def test_binding_record_pauses_the_first_edit(project: Path) -> None:
    record = decision(project, "Escritura atómica", scope=["code:src/store/**"], body="Siempre con os.replace.")

    reason = paused(pre_tool_use(edit(project, "src/store/files.py"), MARKED, NOW))

    assert record in reason and "Siempre con os.replace." in reason
    assert "make the same call again" in reason and "ask the user" in reason


def test_without_the_marker_it_only_informs(project: Path) -> None:
    # Sin la marca del filtro de shell, pausar podría repetirse sin fin.
    decision(project, "Escritura atómica", scope=["code:src/**"])
    assert "Escritura atómica" in context(pre_tool_use(edit(project, "src/a.py"), {"ANCHOR_PRE_EDIT_MARKED": "0"}, NOW))


def test_pending_proposals_never_pause(project: Path) -> None:
    decision(project, "Quizá sin pydantic", scope=["code:src/**"], accept=False)
    assert "not binding" in context(pre_tool_use(edit(project, "src/a.py"), MARKED, NOW))


def test_nothing_to_say_means_no_output(project: Path) -> None:
    decision(project, "Usar uv")  # global: ya está en el resumen de la sesión
    decision(project, "Escritura atómica", scope=["code:src/store/**"])

    assert pre_tool_use(edit(project, "src/cli.py"), {}, NOW) == ""


def test_pending_proposal_is_flagged_as_not_binding(project: Path) -> None:
    record = decision(project, "Quizá sin pydantic", scope=["code:src/**"], accept=False)

    text = context(pre_tool_use(edit(project, "src/cli.py", tool="Write"), {}, NOW))

    assert record in text and "not binding" in text


def test_delivery_is_logged(project: Path) -> None:
    record = decision(project, "Escritura atómica", scope=["code:src/**"])
    environ = {"ANCHOR_ACTOR": "agent:claude-code:test"}

    pre_tool_use(edit(project, "src/a.py"), environ, NOW)

    delivered = [e for e in EventLog(project).read_all()[0] if e.kind is EventKind.CONTEXT_DELIVERED]
    assert len(delivered) == 1
    assert delivered[0].actor == "agent:claude-code:test"
    assert delivered[0].data["included"] == [record] and delivered[0].data["trigger"] == "pre-tool-use"
    assert delivered[0].data["paused"] is False


@pytest.mark.parametrize("raw", ["", "no es json", "[]", '{"tool_input": "x"}', '{"tool_input": {"file_path": 3}}'])
def test_garbage_input_is_silent(raw: str) -> None:
    assert pre_tool_use(raw, {}, NOW) == ""


def test_outside_a_project_or_the_project_is_silent(project: Path, tmp_path: Path) -> None:
    decision(project, "Todo", scope=["code:**"])
    elsewhere = tmp_path / "otro"
    elsewhere.mkdir()

    assert pre_tool_use(edit(elsewhere, "a.py"), {}, NOW) == ""
    payload = json.loads(edit(project, "a.py"))
    payload["tool_input"]["file_path"] = str(elsewhere / "a.py")
    assert pre_tool_use(json.dumps(payload), {}, NOW) == ""
    assert pre_tool_use(edit(project, ".anchor/records/x.md"), {}, NOW) == ""


def test_plugin_registers_the_hook_on_edits() -> None:
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    assert hooks[0]["matcher"] == "Edit|Write|MultiEdit|NotebookEdit"
    assert hooks[0]["hooks"][0]["command"] == '"${CLAUDE_PLUGIN_ROOT}/bin/anchor-pre-edit"'


# --- el filtro de shell --------------------------------------------------------


def run_gate(tmp_path: Path, project: Path, file: str, session: str = "s-1") -> list[str]:
    """Ejecuta `anchor-pre-edit` con un `anchor` falso que apunta cada llamada."""
    bin_dir = tmp_path / "bin"
    if not bin_dir.exists():
        bin_dir.mkdir()
        shutil.copy(PLUGIN / "bin" / "anchor-pre-edit", bin_dir / "anchor-pre-edit")
        shutil.copy(PLUGIN / "bin" / "anchor-lib.sh", bin_dir / "anchor-lib.sh")
        fake = bin_dir / "anchor"
        # Solo órdenes internas de bash: `cat` y `dirname` son dos procesos más por llamada.
        shebang = "#!/usr/bin/bash\n" if os.name == "nt" else f"#!{BASH}\n"
        fake.write_text(shebang + "IFS= read -r -d '' _ || :\n"
                        'echo "$@ marked=${ANCHOR_PRE_EDIT_MARKED:-}" >> "${0%/*}/calls"\n', encoding="utf-8", newline="\n")
        fake.chmod(0o755)
    payload = json.loads(edit(project, file))
    payload["session_id"] = session
    env = {**os.environ, "CLAUDE_PROJECT_DIR": project.as_posix(), "CLAUDE_PLUGIN_DATA": (tmp_path / "data").as_posix()}
    result = subprocess.run([BASH, str(bin_dir / "anchor-pre-edit")], input=json.dumps(payload), env=env,
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0
    calls = bin_dir / "calls"
    return calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []


@pytest.mark.skipif(BASH is None, reason="needs bash")
def test_gate_skips_projects_without_scoped_records(tmp_path: Path, project: Path) -> None:
    decision(project, "Usar uv")
    assert run_gate(tmp_path, project, "src/a.py") == []


@pytest.mark.skipif(BASH is None, reason="needs bash")
def test_gate_skips_projects_without_anchor(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    assert run_gate(tmp_path, plain, "a.py") == []


@pytest.mark.skipif(BASH is None, reason="needs bash")
def test_gate_asks_once_per_file_and_session(tmp_path: Path, project: Path) -> None:
    decision(project, "Escritura atómica", scope=["code:src/**"])

    assert run_gate(tmp_path, project, "src/a.py") == ["hook claude-code pre-tool-use marked=1"]
    assert len(run_gate(tmp_path, project, "src/a.py")) == 1  # misma sesión, mismo archivo: no pregunta
    assert len(run_gate(tmp_path, project, "src/b.py")) == 2  # otro archivo
    assert len(run_gate(tmp_path, project, "src/a.py", session="s-2")) == 3  # otra sesión


@pytest.mark.skipif(BASH is None, reason="needs bash")
def test_gate_without_a_session_asks_but_never_marks(tmp_path: Path, project: Path) -> None:
    decision(project, "Escritura atómica", scope=["code:src/**"])
    assert run_gate(tmp_path, project, "src/a.py", session="") == ["hook claude-code pre-tool-use marked="]


# --- decisiones que no aceptó un humano (dec_01MAJFT5ADFHBG1K1D0Y7RW3DR) -------


def agent_decision(root: Path, title: str, *, scope: list[str], body: str = "") -> str:
    """Propuesta y aceptada por un agente: obliga en el papel, pero el usuario no la confirmó."""
    service = RecordService(root, Session.start("agent:claude-code:test"))
    record = service.propose(record_type="memory.decision", title=title, scope=scope, body=body)
    service.accept(record.id)
    return str(record.id)


def test_agent_accepted_decision_informs_without_pausing(project: Path) -> None:
    record = agent_decision(project, "Escritura atómica", scope=["code:src/**"], body="Siempre con os.replace.")

    text = context(pre_tool_use(edit(project, "src/a.py"), MARKED, NOW))

    assert record in text and "Siempre con os.replace." in text
    assert "NOT confirmed by the user (accepted by agent:claude-code:test)" in text
    assert "ask the user before relying on them" in text

    delivered = [e for e in EventLog(project).read_all()[0] if e.kind is EventKind.CONTEXT_DELIVERED]
    assert delivered[-1].data["paused"] is False and delivered[-1].data["unconfirmed"] == [record]


def test_human_accepted_decision_still_pauses_next_to_an_unconfirmed_one(project: Path) -> None:
    mine = decision(project, "Escritura atómica", scope=["code:src/**"])
    theirs = agent_decision(project, "Sin pydantic", scope=["code:src/**"])

    reason = paused(pre_tool_use(edit(project, "src/a.py"), MARKED, NOW))

    assert mine in reason and theirs in reason
    line = next(line for line in reason.splitlines() if theirs in line)
    assert "NOT confirmed by the user" in line
    assert "NOT confirmed" not in next(line for line in reason.splitlines() if mine in line)


def test_hand_written_active_decision_does_not_pause(project: Path) -> None:
    from helpers import make_record

    from anchor.store.record_store import RecordStore

    record = make_record("memory.decision", title="Escrita a mano", scope=["code:src/**"])
    RecordStore(project).save(record)

    text = context(pre_tool_use(edit(project, "src/a.py"), MARKED, NOW))

    assert str(record.id) in text and "NOT confirmed by the user (no acceptance recorded)" in text
