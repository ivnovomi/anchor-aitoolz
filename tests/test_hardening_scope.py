"""Endurecimiento de los ámbitos `code:`: normalización en un solo sitio,
`::símbolo`, rutas que salen del proyecto, patrones patológicos y avisos."""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from anchor.context import scope
from anchor.interfaces.cli import main
from anchor.services.records import RecordService, Session
from anchor.store.project import init_project
from anchor.store.record_store import RecordStore
from anchor.store.records import RecordFormatError

from helpers import make_record


def test_normalize_turns_backslashes_into_slashes(tmp_path: Path) -> None:
    assert scope.normalize("src\\a\\x.py", tmp_path) == "src/a/x.py"
    assert scope.normalize(str(tmp_path / "src" / "a" / "x.py"), tmp_path) == "src/a/x.py"


def test_normalize_collapses_dot_dot(tmp_path: Path) -> None:
    assert scope.normalize("src/../src/a/./x.py", tmp_path) == "src/a/x.py"
    assert scope.normalize("./src/a.py", tmp_path) == "src/a.py"


def test_paths_that_escape_the_root_never_match(tmp_path: Path) -> None:
    escaped = scope.normalize("src/../../outside.py", tmp_path)
    assert escaped.startswith("../")
    assert not scope.matches("**", escaped)
    outside = scope.normalize(str(tmp_path.parent / "elsewhere" / "x.py"), tmp_path)
    assert not scope.matches("**", outside)


def test_patterns_are_normalized_like_paths() -> None:
    assert scope.matches("src\\a\\**", "src/a/x.py")
    assert scope.matches("./src/a/", "src/a/b/c.py")
    assert scope.matches("src/x/../a/**", "src/a/b.py")
    assert not scope.matches("../**", "src/a.py")


def test_symbol_suffix_is_ignored_for_file_matching() -> None:
    record = make_record(scope=["code:src/a/x.py::Store.save"])
    assert scope.code_patterns(record) == ["src/a/x.py"]
    assert scope.applies_to(record, ["src/a/x.py"], []) == ["src/a/x.py"]
    assert scope.applies_to(record, ["src/a/y.py"], []) == []


def test_glob_semantics_are_kept() -> None:
    assert scope.matches("**/x.py", "x.py")
    assert scope.matches("**/x.py", "a/b/x.py")
    assert scope.matches("src/*.py", "src/a.py")
    assert not scope.matches("src/*.py", "src/a/b.py")
    assert scope.matches("src/**", "src/a/b/c.py")
    assert scope.matches("src", "src/a/b")
    assert scope.matches("src/?.py", "src/a.py")
    assert not scope.matches("src/?.py", "src/ab.py")
    assert scope.matches("src/**/test_*.py", "src/test_a.py")
    assert scope.matches("src/**/test_*.py", "src/x/y/test_a.py")
    assert not scope.matches("src/**/test_*.py", "src/x/y/a_test.py")
    assert scope.matches("a+b(c)[d]/*", "a+b(c)[d]/e")  # caracteres de regex, literales


_PATHOLOGICAL = """
    import sys, time
    from anchor.context.scope import matches
    pattern = "*a" * 25 + "b"
    path = "a" * 60
    start = time.perf_counter()
    result = matches(pattern, path)
    print(result, time.perf_counter() - start)
"""


def test_pathological_pattern_is_fast() -> None:
    """Con el traductor a regex anterior, esto no terminaba (backtracking)."""
    try:
        out = subprocess.run([sys.executable, "-c", textwrap.dedent(_PATHOLOGICAL)],
                             capture_output=True, text=True, timeout=10, check=True).stdout
    except subprocess.TimeoutExpired:
        pytest.fail("matching a pathological pattern took more than 10 s")
    result, elapsed = out.split()
    assert result == "False"
    assert float(elapsed) < 0.05


def test_pattern_problems() -> None:
    assert scope.pattern_problems("code:src/a/**") == []
    assert scope.pattern_problems("code:src/a.py::Store.save") == []
    assert scope.pattern_problems("topic:storage") == []  # otros prefijos: texto libre
    assert any("'/'" in p for p in scope.pattern_problems("code:src\\a\\**"))
    assert any("absolute" in p for p in scope.pattern_problems("code:/etc/**"))
    assert any("absolute" in p for p in scope.pattern_problems("code:C:/x/**"))
    assert any("outside" in p for p in scope.pattern_problems("code:../x/**"))
    assert any("***" in p for p in scope.pattern_problems("code:src/***"))


def test_propose_rejects_invalid_scope_patterns(tmp_path: Path) -> None:
    init_project(tmp_path)
    service = RecordService(tmp_path, Session.start("human:owner"))
    with pytest.raises(RecordFormatError, match="scope"):
        service.propose(record_type="memory.decision", title="Mal", scope=["code:../x/**"])
    assert service.propose(record_type="memory.decision", title="Bien", scope=["code:src/**"]).scope == ["code:src/**"]


def test_doctor_warns_about_bad_scope_patterns(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    init_project(tmp_path)
    RecordStore(tmp_path).save(make_record(n=1, scope=["code:src\\a\\**", "code:src/b/**"]))
    assert main(["doctor", str(tmp_path), "--json"]) == 0  # avisos, no errores
    findings = json.loads(capsys.readouterr().out)["findings"]
    assert [f["code"] for f in findings] == ["scope-pattern"]
    assert findings[0]["severity"] == "warning"


def test_cli_context_resolves_files_against_the_current_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    init_project(tmp_path)
    service = RecordService(tmp_path, Session.start("human:owner"))
    decision = service.propose(record_type="memory.decision", title="Regla de a", scope=["code:src/a/**"])
    service.accept(decision.id)
    (tmp_path / "src" / "a").mkdir(parents=True)
    monkeypatch.chdir(tmp_path / "src")
    monkeypatch.delenv("ANCHOR_ACTOR", raising=False)
    monkeypatch.delenv("ANCHOR_SESSION", raising=False)
    assert main(["context", "a/x.py", "--json"]) == 0
    package = json.loads(capsys.readouterr().out)
    assert package["files"] == ["src/a/x.py"]
    ids = [item["id"] for section in package["sections"] for item in section["items"]]
    assert str(decision.id) in ids


# --- QA cycle 1: N5 ----------------------------------------------------------------


@pytest.mark.parametrize("entry", ["code:", "code:  ", "code:::f", "code:./"])
def test_empty_code_paths_are_flagged(entry: str) -> None:
    assert any("empty" in p for p in scope.pattern_problems(entry))


def test_dot_dot_after_a_wildcard_is_flagged_and_never_matches() -> None:
    assert any(".." in p for p in scope.pattern_problems("code:src/**/../../x"))
    assert any(".." in p for p in scope.pattern_problems("code:src/*/../x"))
    assert scope.pattern_problems("code:src/a/../b/**") == []  # sin comodín antes: se puede resolver
    assert not scope.matches("src/**/../../x/**", "x/a.py")
    assert not scope.matches("src/*/../x", "src/x")


def test_matches_normalizes_its_path_argument() -> None:
    assert not scope.matches("src/**", "src/../x.py")
    assert scope.matches("src/**", "src/a/../b.py")
    assert scope.matches("src/**", "src\\a.py")
    assert not scope.matches("**", "/abs/x.py")


# --- QA cycle 1: N2 y N6 (doctor lee una vez; recover cuenta los avisos) -----------


def test_doctor_loads_the_records_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    init_project(tmp_path)
    RecordStore(tmp_path).save(make_record(n=1))
    calls = []
    original = RecordStore.load_all

    def counting(self: RecordStore):  # type: ignore[no-untyped-def]
        calls.append(1)
        return original(self)

    monkeypatch.setattr(RecordStore, "load_all", counting)
    assert main(["doctor", str(tmp_path)]) == 0
    assert len(calls) == 1


def test_recover_counts_scope_pattern_warnings(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    init_project(tmp_path)
    RecordStore(tmp_path).save(make_record(n=1, scope=["code:src\\a\\**"]))
    assert main(["recover", "--json", "--project", str(tmp_path)]) == 0
    integrity = json.loads(capsys.readouterr().out)["integrity"]
    assert integrity == {"errors": 0, "warnings": 1}


# --- QA cycle 2: R4 una ruta vacía no es "todo el proyecto" -------------------------


@pytest.mark.parametrize("pattern", ["", "  ", "::f", "./", "."])
def test_an_empty_path_never_matches(pattern: str) -> None:
    assert scope.normalize_pattern(pattern) is None
    assert not scope.matches(pattern, "src/a.py")


def test_a_record_whose_only_code_entry_is_empty_applies_nowhere(tmp_path: Path) -> None:
    from anchor.context.engine import build

    init_project(tmp_path)
    RecordStore(tmp_path).save(make_record(n=1, scope=["code:"]))
    record = make_record(n=1, scope=["code:"])
    assert not scope.is_global(record)
    assert scope.applies_to(record, ["src/a.py"], ["src/**"]) == []
    package = build(tmp_path, files=["src/a.py"], related=False)
    assert package.sections["decisions"] == []
