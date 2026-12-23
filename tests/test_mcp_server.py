"""Pruebas del servidor MCP, en proceso, con el cliente oficial del SDK."""

import json
import re
import subprocess
import sys
from pathlib import Path

import anyio
import pytest
from mcp import Client

from anchor.domain.record import Status
from anchor.interfaces.mcp_server import build_server
from anchor.services.records import RecordService, Session
from anchor.store.event_log import EventLog
from anchor.store.project import init_project
from anchor.store.record_store import RecordStore

REPO = Path(__file__).resolve().parents[1]
ACTOR = "agent:claude-code:test-model"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    init_project(tmp_path)
    service = RecordService(tmp_path, Session.start("human:owner"))
    decision = service.propose(record_type="memory.decision", title="Usar uv para gestionar Python", importance=5)
    service.accept(decision.id)
    return tmp_path


def call(root: Path, tool: str, **arguments: object) -> tuple[bool, str]:
    async def go() -> tuple[bool, str]:
        async with Client(build_server(root, ACTOR)) as client:
            result = await client.call_tool(tool, arguments)
            return bool(result.is_error), "".join(block.text for block in result.content if hasattr(block, "text"))

    return anyio.run(go)


def tool_names(root: Path) -> set[str]:
    async def go() -> set[str]:
        async with Client(build_server(root, ACTOR)) as client:
            return {tool.name for tool in (await client.list_tools()).tools}

    return anyio.run(go)


def test_tools_offered_and_no_way_to_accept(project: Path) -> None:
    names = tool_names(project)

    assert names == {"anchor_recover", "anchor_context", "anchor_query", "anchor_show", "anchor_propose", "anchor_task", "anchor_checkpoint"}
    assert not any("accept" in name or "reject" in name for name in names)


def test_recover(project: Path) -> None:
    error, text = call(project, "anchor_recover")

    assert not error and "Decisions in force (1)" in text and "Usar uv para gestionar Python" in text


def test_query_and_show(project: Path) -> None:
    _, found = call(project, "anchor_query", question="¿qué usamos para gestionar Python?")
    record_id = re.search(r"dec_[0-9A-Z]{26}", found).group(0)
    _, shown = call(project, "anchor_show", record_id=record_id)

    assert record_id.startswith("dec_") and "Usar uv para gestionar Python" in shown


def test_propose_is_only_a_proposal_by_the_agent(project: Path) -> None:
    error, text = call(project, "anchor_propose", record_type="memory.decision", title="Usar ruff", source="README.md")

    record_id = text.split()[1].rstrip(":")
    [record] = [f.record for f in RecordStore(project).load_all() if f.record and str(f.record.id) == record_id]
    assert not error and "/anchor:review" in text
    events, _ = EventLog(project).read_all()
    assert record.status is Status.PROPOSED
    assert [e.actor for e in events if str(e.subject) == record_id] == [ACTOR]


def test_checkpoint(project: Path) -> None:
    error, text = call(project, "anchor_checkpoint", summary="Probado el servidor MCP.")

    events, _ = EventLog(project).read_all()
    assert not error and text.startswith("checkpoint chk_")
    assert events[-1].actor == ACTOR


def test_errors_come_back_as_tool_errors(project: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    assert call(project, "anchor_show", record_id="dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1")[0]
    assert call(project, "anchor_show", record_id="../../etc/passwd")[0]
    assert call(project, "anchor_propose", record_type="memory.decision", title="x", importance=9)[0]

    error, text = call(tmp_path_factory.mktemp("plain"), "anchor_recover")
    assert error and "/anchor:start" in text


def test_cli_does_not_import_the_mcp_sdk() -> None:
    code = "import sys, anchor.interfaces.cli; print(any(m == 'mcp' or m.startswith('mcp.') for m in sys.modules))"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)

    assert result.stdout.strip() == "False"


def test_plugin_mcp_config_uses_the_pinned_cli() -> None:
    config = json.loads((REPO / "plugins" / "anchor" / ".mcp.json").read_text(encoding="utf-8"))
    pinned = (REPO / "plugins" / "anchor" / "cli-version").read_text(encoding="utf-8").strip()
    server = config["mcpServers"]["anchor"]

    assert server["command"] == "uvx"
    assert server["args"] == ["--from", f"git+https://github.com/ivnovomi/anchor-aitoolz@{pinned}", "anchor", "mcp"]


def test_task_progress_but_no_closing(project: Path) -> None:
    task = RecordService(project, Session.start("human:owner")).propose(record_type="task.item", title="Guía")

    error, text = call(project, "anchor_task", record_id=str(task.id), action="done", note="hecha")
    assert not error and "done_claimed" in text and "/anchor:review" in text

    error, text = call(project, "anchor_task", record_id=str(task.id), action="close")
    assert error and "unknown action" in text
    error, text = call(project, "anchor_task", record_id="tsk_nope", action="start")
    assert error


def test_context_for_files(project: Path) -> None:
    service = RecordService(project, Session.start("human:owner"))
    store = service.accept(service.propose(record_type="memory.decision", title="Escritura atómica",
                                           scope=["code:src/anchor/store/**"]).id)

    error, text = call(project, "anchor_context", files=["src/anchor/store/records.py"])
    assert not error and str(store.id) in text and "Usar uv para gestionar Python" in text

    error, text = call(project, "anchor_context")
    assert error and "say what the context is for" in text
