"""Motor de contexto: lo que aplica a unos archivos o a una tarea (FR-401–FR-404)."""

import json
from pathlib import Path

import pytest

from anchor.context.engine import ContextError, build, render
from anchor.context.scope import matches, normalize, overlaps
from anchor.domain.event import EventKind
from anchor.domain.record import Record
from anchor.interfaces.cli import main
from anchor.services.records import RecordService, Session
from anchor.store.event_log import EventLog
from anchor.store.project import init_project


@pytest.fixture
def project(tmp_path: Path) -> Path:
    init_project(tmp_path)
    return tmp_path


def owner(root: Path) -> RecordService:
    return RecordService(root, Session.start("human:owner"))


def accepted(root: Path, title: str, *, scope: list[str] | None = None, importance: int = 3,
             body: str = "", record_type: str = "memory.decision") -> Record:
    service = owner(root)
    record = service.propose(record_type=record_type, title=title, scope=scope, importance=importance, body=body)
    return service.accept(record.id)


def ids(package, section: str) -> list[str]:  # type: ignore[no-untyped-def]
    return [str(item.record.id) for item in package.sections[section]]


# --- ámbitos ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("src/anchor/store/**", "src/anchor/store/records.py", True),
        ("src/anchor/store/**", "src/anchor/index/sqlite_index.py", False),
        ("src/anchor/store/safe_yaml.py", "src/anchor/store/safe_yaml.py", True),
        ("src/anchor", "src/anchor/cli.py", True),  # una carpeta cubre lo que contiene
        ("*.md", "README.md", True),
        ("*.md", "docs/guide.md", False),  # `*` no cruza carpetas
        ("**/*.md", "docs/a/guide.md", True),
        ("docs/?.md", "docs/a.md", True),
    ],
)
def test_scope_patterns(pattern: str, path: str, expected: bool) -> None:
    assert matches(pattern, path) is expected


def test_overlap_and_paths(tmp_path: Path) -> None:
    assert overlaps("src/anchor/**", "src/anchor/index/**")
    assert not overlaps("src/anchor/**", "docs/**")
    assert normalize(tmp_path / "src" / "x.py", tmp_path) == "src/x.py"
    assert normalize("./src\\x.py", tmp_path) == "src/x.py"


# --- qué entra -------------------------------------------------------------------


def test_only_what_applies_to_the_files(project: Path) -> None:
    store = accepted(project, "Escritura atómica", scope=["code:src/anchor/store/**"])
    index = accepted(project, "FTS5 para buscar", scope=["code:src/anchor/index/**"])
    everywhere = accepted(project, "Python 3.12–3.15")
    rule = accepted(project, "No tocar la política", record_type="policy.constraint", scope=["code:src/**"])

    package = build(project, files=["src/anchor/store/records.py"])

    assert ids(package, "constraints") == [str(rule.id)]
    assert ids(package, "decisions") == [str(store.id), str(everywhere.id)]  # lo específico antes que lo global
    assert str(index.id) not in package.included_ids()
    assert package.sections["decisions"][0].why == "applies to src/anchor/store/**"
    assert package.sections["decisions"][1].why == "whole project"


def test_pending_proposals_are_flagged_not_binding(project: Path) -> None:
    proposal = owner(project).propose(record_type="memory.decision", title="Forma canónica",
                                      scope=["code:src/anchor/store/**"], body="Detalle largo")
    owner(project).propose(record_type="memory.decision", title="Global y pendiente")

    package = build(project, files=["src/anchor/store/records.py"])

    assert ids(package, "pending") == [str(proposal.id)]  # las globales pendientes serían ruido
    assert ids(package, "decisions") == []
    assert "not binding yet" in render(package)


def test_task_brings_its_scope(project: Path) -> None:
    store = accepted(project, "Escritura atómica", scope=["code:src/anchor/store/**"])
    task = owner(project).propose(record_type="task.item", title="Mejorar el guardado",
                                  scope=["code:src/anchor/store/**"])

    package = build(project, task=str(task.id))

    assert ids(package, "task") == [str(task.id)]
    assert ids(package, "decisions") == [str(store.id)]


def test_related_records_by_text(project: Path) -> None:
    note = owner(project).propose(record_type="memory.note", title="El guardado usa archivos temporales")
    owner(project).accept(note.id)

    package = build(project, task="cambiar el guardado de registros")

    assert ids(package, "related") == [str(note.id)]


def test_needs_something_to_work_on(project: Path) -> None:
    with pytest.raises(ContextError, match="say what the context is for"):
        build(project)
    decision = accepted(project, "Usar uv")
    with pytest.raises(ContextError, match="not a task"):
        build(project, task=str(decision.id))


# --- presupuesto (FR-402) --------------------------------------------------------


def test_mandatory_records_are_shortened_never_dropped(project: Path) -> None:
    long_body = "palabra " * 400  # ~800 tokens cada una
    low = accepted(project, "Poco importante", importance=1, body=long_body)
    high = accepted(project, "Muy importante", importance=5, body=long_body, scope=["code:src/**"])

    package = build(project, files=["src/x.py"], budget=1000)

    items = {str(i.record.id): i for i in package.sections["decisions"]}
    assert set(items) == {str(low.id), str(high.id)}
    assert items[str(high.id)].full and not items[str(low.id)].full  # se resume primero lo global y menos importante
    assert package.estimated_tokens <= 1000
    assert any("title only" in w for w in package.warnings)


def test_a_task_that_does_not_fit_keeps_its_title(project: Path) -> None:
    accepted(project, "Muy larga", body="palabra " * 400, scope=["code:src/**"])
    task = owner(project).propose(record_type="task.item", title="Otra cosa", body="x " * 2000)

    package = build(project, files=["src/x.py"], task=str(task.id), budget=900)

    # La tarea no cabe entera: queda su título.
    assert ids(package, "task") == [str(task.id)] and not package.sections["task"][0].full


# --- CLI, evento y JSON ----------------------------------------------------------


def test_cli_json_and_delivery_event(
    project: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    decision = accepted(project, "Escritura atómica", scope=["code:src/anchor/store/**"])

    # Las rutas de FILE son relativas a la carpeta actual (como en cualquier
    # comando de terminal), así que el comando se ejecuta desde el proyecto.
    monkeypatch.chdir(project)
    assert main(["context", "src/anchor/store/records.py", "--json", "--project", str(project)]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["schema"] == "anchor.context/1" and payload["tokens_are_estimated"] is True
    [section] = payload["sections"]
    assert section["kind"] == "decisions"
    assert section["items"][0]["cite"] == {
        "record": str(decision.id), "path": f".anchor/records/memory/{decision.id}.md",
    }

    events, _ = EventLog(project).read_all()
    delivered = [e for e in events if e.kind is EventKind.CONTEXT_DELIVERED]
    assert len(delivered) == 1
    assert delivered[0].data["included"] == [str(decision.id)]
    assert delivered[0].data["files"] == ["src/anchor/store/records.py"]


def test_cli_without_anything_is_a_usage_error(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["context", "--project", str(project)]) == 2
    assert "say what the context is for" in capsys.readouterr().err
