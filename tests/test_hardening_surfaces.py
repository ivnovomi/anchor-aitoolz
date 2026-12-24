"""Endurecimiento de las superficies CLI y MCP: buscar por id, ámbitos por MCP,
límites de `recover` y que el servidor MCP no dependa del CLI."""

import pathlib
import subprocess
import sys
import textwrap
from pathlib import Path

import anyio
import pytest
from mcp import Client

from anchor.interfaces.cli import main
from anchor.interfaces.mcp_server import build_server
from anchor.services.records import RecordService, Session
from anchor.store.project import init_project, records_dir
from anchor.store.records import dump_record

from helpers import make_record

ACTOR = "agent:claude-code:test-model"


def call(root: Path, tool: str, **arguments: object) -> tuple[bool, str]:
    async def go() -> tuple[bool, str]:
        async with Client(build_server(root, ACTOR)) as client:
            result = await client.call_tool(tool, arguments)
            return bool(result.is_error), "".join(block.text for block in result.content if hasattr(block, "text"))

    return anyio.run(go)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    init_project(tmp_path)
    return tmp_path


def _mismatched(root: Path) -> tuple[str, str]:
    """Un archivo con el nombre de un id y otro id dentro."""
    inner, outer = make_record(n=1, title="El de dentro"), make_record(n=2)
    (records_dir(root) / "memory" / f"{outer.id}.md").write_bytes(dump_record(inner).encode())
    return str(outer.id), str(inner.id)


# --- 4. buscar por id ------------------------------------------------------------


def test_mcp_show_refuses_a_file_whose_id_differs(project: Path) -> None:
    requested, inner = _mismatched(project)
    error, text = call(project, "anchor_show", record_id=requested)
    assert error
    assert inner in text  # el mensaje dice qué hay dentro


def test_mcp_show_never_globs_with_raw_input(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    patterns: list[str] = []
    original = pathlib.Path.rglob

    def spy(self: pathlib.Path, pattern: str, *args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        patterns.append(pattern)
        return original(self, pattern, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "rglob", spy)
    for bad in ["*", "dec_*", "../../x", "**/*"]:
        assert call(project, "anchor_show", record_id=bad)[0]
    assert patterns == []


def test_mcp_show_still_finds_a_record(project: Path) -> None:
    service = RecordService(project, Session.start("human:owner"))
    record = service.propose(record_type="memory.decision", title="Una decisión")
    error, text = call(project, "anchor_show", record_id=f" {record.id} ")
    assert not error and "Una decisión" in text


def test_cli_show_by_id_refuses_a_file_whose_id_differs(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    requested, inner = _mismatched(project)
    assert main(["show", requested, "--project", str(project)]) == 1
    assert inner in capsys.readouterr().err


# --- 7. ámbitos por MCP y límites de recover ------------------------------------


def test_scoped_mcp_proposal_reaches_context_once_accepted(project: Path) -> None:
    error, text = call(project, "anchor_propose", record_type="memory.decision", title="Regla del almacén",
                       body="Escribir siempre de forma atómica.", scope=["code:src/store/**"])
    assert not error, text
    record_id = text.split()[1].rstrip(":")
    RecordService(project, Session.start("human:owner")).accept(make_id(record_id))

    error, context = call(project, "anchor_context", files=["src/store/x.py"])
    assert not error and record_id in context and "applies to src/store/**" in context
    error, other = call(project, "anchor_context", files=["src/other/y.py"])
    assert not error and record_id not in other


def test_mcp_proposal_with_an_invalid_scope_is_refused(project: Path) -> None:
    error, text = call(project, "anchor_propose", record_type="memory.decision", title="Mal",
                       scope=["code:../fuera/**"])
    assert error and "scope" in text


def test_cli_recover_rejects_a_negative_limit(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["recover", "--max-chars", "-5", "--project", str(project)]) == 2
    assert main(["recover", "--max-chars", "0", "--project", str(project)]) == 2


def test_cli_and_mcp_recover_limits_agree(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Los dos aceptan un límite positivo y lo respetan."""
    assert main(["recover", "--max-chars", "1500", "--project", str(project)]) == 0
    assert len(capsys.readouterr().out) <= 1500
    error, text = call(project, "anchor_recover", max_chars=1500)
    assert not error and len(text) <= 1500


# --- 8. el servidor MCP no importa el CLI ----------------------------------------

_NO_CLI = """
    import sys, anyio
    from pathlib import Path
    from mcp import Client
    from anchor.interfaces.mcp_server import build_server
    from anchor.services.records import RecordService, Session
    root = Path(sys.argv[1])
    record = RecordService(root, Session.start("human:owner")).propose(record_type="memory.note", title="Nota")
    async def go():
        async with Client(build_server(root, "agent:claude-code:x")) as client:
            result = await client.call_tool("anchor_show", {"record_id": str(record.id)})
            assert not result.is_error
    anyio.run(go)
    print("anchor.interfaces.cli" in sys.modules)
"""


def test_mcp_server_does_not_load_the_cli(project: Path) -> None:
    out = subprocess.run([sys.executable, "-c", textwrap.dedent(_NO_CLI), str(project)],
                         capture_output=True, text=True, timeout=60, check=True).stdout
    assert out.strip() == "False"


def make_id(text: str):  # type: ignore[no-untyped-def]
    from anchor.domain.ids import RecordId

    return RecordId.parse(text)


# --- QA cycle 1: N6 paridad CLI/MCP ------------------------------------------------


@pytest.mark.parametrize("value", [0, -5])
def test_mcp_recover_rejects_a_non_positive_limit(project: Path, value: int) -> None:
    error, text = call(project, "anchor_recover", max_chars=value)
    assert error and "greater than 0" in text


def test_mcp_recover_only_clamps_the_upper_bound(project: Path) -> None:
    RecordService(project, Session.start("human:owner")).propose(record_type="memory.decision", title="X " * 80)
    error, text = call(project, "anchor_recover", max_chars=500)
    assert not error and len(text) <= 500
    error, text = call(project, "anchor_recover", max_chars=1_000_000)
    assert not error and len(text) <= 10_000


def test_cli_propose_refuses_checkpoints(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["propose", "checkpoint.session", "Falso", "--project", str(project)]) == 1
    assert "anchor checkpoint" in capsys.readouterr().err


def test_mcp_propose_refuses_checkpoints(project: Path) -> None:
    error, text = call(project, "anchor_propose", record_type="checkpoint.session", title="Falso")
    assert error and "anchor checkpoint" in text


# --- QA cycle 2: R2 índice ocupado ---------------------------------------------------


@pytest.fixture
def busy_index(project: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    import sqlite3

    from anchor.index.sqlite_index import RecordIndex

    RecordService(project, Session.start("human:owner")).propose(record_type="memory.note", title="Algo")
    RecordIndex(project).sync()
    monkeypatch.setattr(RecordIndex, "busy_timeout", 0.1)
    holder = sqlite3.connect(RecordIndex(project).path, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    yield project
    holder.execute("ROLLBACK")
    holder.close()


def test_cli_reports_a_busy_index_without_a_traceback(busy_index: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["query", "algo", "--project", str(busy_index)]) == 1
    err = capsys.readouterr().err
    assert "index is busy" in err and "Traceback" not in err


def test_mcp_reports_a_busy_index_clearly(busy_index: Path) -> None:
    error, text = call(busy_index, "anchor_query", question="algo")
    assert error and "index is busy" in text


def test_a_write_succeeds_even_if_the_index_is_busy(busy_index: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """El índice es una caché: si está ocupado, la propuesta se guarda igual."""
    assert main(["propose", "memory.note", "Otra", "--project", str(busy_index)]) == 0
    assert "proposed" in capsys.readouterr().out
    error, text = call(busy_index, "anchor_propose", record_type="memory.note", title="Por MCP")
    assert not error, text


# --- N8: el registro de eventos no se puede escribir --------------------------------


@pytest.fixture
def unloggable(project: Path) -> Path:
    """`events.lock` es una carpeta: no se puede abrir, el resto funciona."""
    RecordService(project, Session.start("human:owner")).propose(
        record_type="policy.constraint", title="Nunca borrar datos", scope=["code:src/**"]
    )
    lock = project / ".anchor" / "cache" / "events.lock"
    lock.unlink(missing_ok=True)
    lock.mkdir(parents=True)
    return project


def _record_files(root: Path) -> list[Path]:
    return sorted(records_dir(root).rglob("*.md"))


def test_context_is_delivered_even_if_the_event_cannot_be_logged(
    unloggable: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(unloggable)
    assert main(["context", "src/a.py", "--project", str(unloggable)]) == 0
    out, err = capsys.readouterr()
    assert "Nunca borrar datos" in out or "src/a.py" in out
    assert "could not log" in err and "events.lock" in err
    error, text = call(unloggable, "anchor_context", files=["src/a.py"])
    assert not error and text


def test_a_write_that_cannot_be_logged_saves_nothing(unloggable: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = _record_files(unloggable)
    assert main(["propose", "memory.note", "Nota", "--project", str(unloggable)]) != 0
    err = capsys.readouterr().err
    assert "events.lock" in err and "Traceback" not in err
    error, text = call(unloggable, "anchor_propose", record_type="memory.note", title="Por MCP")
    assert error and "events.lock" in text
    assert _record_files(unloggable) == before  # nada a medias: se puede volver a intentar


def test_if_logging_fails_after_saving_the_message_says_so(
    project: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from anchor.store import event_log

    def full(*_: object, **__: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(event_log, "append_line", full)
    assert main(["propose", "memory.note", "Nota", "--project", str(project)]) == 1
    err = capsys.readouterr().err
    [saved] = _record_files(project)
    assert f"saved as {saved.stem}" in err and "No space left on device" in err
    error, text = call(project, "anchor_propose", record_type="memory.note", title="Por MCP")
    assert error and "saved as" in text and "No space left on device" in text


def test_mcp_tool_errors_carry_the_reason(project: Path) -> None:
    (project / ".anchor" / "records" / "memory").rmdir()
    (project / ".anchor" / "records" / "memory").write_text("no soy una carpeta")
    error, text = call(project, "anchor_propose", record_type="memory.note", title="Nota")
    assert error and "memory" in text and text != "Error executing tool anchor_propose"


# --- F4: el servidor MCP solo actúa como agente -------------------------------------


@pytest.mark.parametrize("actor", ["human:owner", "plugin:x", "importer:y", "no-valido"])
def test_the_mcp_server_never_acts_as_a_human(project: Path, actor: str, capsys: pytest.CaptureFixture[str]) -> None:
    from anchor.store.record_store import RecordStore

    async def go() -> None:
        async with Client(build_server(project, actor)) as client:
            result = await client.call_tool("anchor_propose", {"record_type": "memory.note", "title": "Nota"})
            assert not result.is_error

    anyio.run(go)
    [item] = RecordStore(project).load_all()
    assert item.record is not None and item.record.provenance.actor == "agent:claude-code:unknown"
    assert "ANCHOR_ACTOR" in capsys.readouterr().err
