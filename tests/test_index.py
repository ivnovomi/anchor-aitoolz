"""Pruebas del índice SQLite derivado."""

import json
from pathlib import Path

import pytest
from helpers import make_record
from hypothesis import given, settings
from hypothesis import strategies as st

from anchor.index.sqlite_index import RecordIndex
from anchor.interfaces.cli import EXIT_INVALID, EXIT_OK, main
from anchor.store.project import init_project, records_dir
from anchor.store.record_store import RecordStore


@pytest.fixture
def project(tmp_path: Path) -> Path:
    init_project(tmp_path)
    store = RecordStore(tmp_path)
    store.save(make_record(n=1, title="Usar uv para gestionar Python", body="Intérpretes 3.12–3.15.\n", importance=4))
    store.save(make_record(n=2, title="Forma canónica de los registros", category="format"))
    store.save(make_record("task.item", n=3, title="Índice de búsqueda", body="FTS5 con SQLite.\n"))
    store.save(make_record(n=4, title="Protección de archivos críticos", status="proposed"))
    return tmp_path


def titles(result) -> list[str]:
    return [hit.title for hit in result.hits]


def test_sync_is_incremental(project: Path) -> None:
    index = RecordIndex(project)

    first = index.sync()
    assert (first.added, first.rebuilt) == (4, True)
    assert index.sync().unchanged == 4

    RecordStore(project).save(make_record(n=1, title="Usar uv y nada más"))
    (records_dir(project) / "memory" / f"{make_record(n=2).id}.md").unlink()
    third = index.sync()

    assert (third.updated, third.removed, third.unchanged) == (1, 1, 2)
    assert titles(index.search("nada")) == ["Usar uv y nada más"]
    assert index.search("canónica").hits == []


def test_search_ignores_case_accents_and_allows_prefix(project: Path) -> None:
    index = RecordIndex(project)
    index.sync()

    assert titles(index.search("CANONICA")) == ["Forma canónica de los registros"]
    assert titles(index.search("indice")) == ["Índice de búsqueda"]
    assert titles(index.search("canon")) == ["Forma canónica de los registros"]  # prefijo
    assert titles(index.search("sqlite")) == ["Índice de búsqueda"]  # en el cuerpo


def test_questions_fall_back_to_any_word(project: Path) -> None:
    index = RecordIndex(project)
    index.sync()

    result = index.search("cómo protegemos los archivos")

    assert result.all_words is False
    assert titles(result)[0] == "Protección de archivos críticos"


def test_status_and_type_filters(project: Path) -> None:
    index = RecordIndex(project)
    RecordStore(project).save(make_record(n=5, title="Usar pip", status="superseded", superseded_by=make_record(n=1).id))
    index.sync()

    assert "Usar pip" not in titles(index.search("usar"))
    assert "Usar pip" in titles(index.search("usar", statuses=None))
    assert titles(index.search("índice", record_type="task")) == ["Índice de búsqueda"]
    assert index.search("índice", record_type="memory").hits == []


def test_edges_are_indexed(project: Path) -> None:
    old, new = make_record(n=5, status="superseded", superseded_by=make_record(n=1).id), make_record(n=1)
    RecordStore(project).save(old)
    index = RecordIndex(project)
    index.sync()

    assert (str(old.id), "superseded_by", str(new.id)) in index.neighbours(str(new.id))


def test_invalid_files_are_tracked_but_not_searchable(project: Path) -> None:
    (records_dir(project) / "memory" / "roto.md").write_text("zanahoria sin frontmatter", encoding="utf-8")
    index = RecordIndex(project)

    report = index.sync()

    assert report.invalid == 1
    assert index.status().fresh
    assert index.search("zanahoria").hits == []


def test_corrupt_index_is_rebuilt(project: Path) -> None:
    index = RecordIndex(project)
    index.sync()
    index.path.write_bytes(b"esto no es sqlite")

    report = index.sync()

    assert report.rebuilt and report.added == 4


def test_status_detects_changes_without_modifying(project: Path) -> None:
    index = RecordIndex(project)
    assert index.status().exists is False
    index.sync()
    RecordStore(project).save(make_record(n=6, title="Nuevo"))

    status = index.status()

    assert not status.fresh and len(status.new) == 1
    assert not index.status().fresh  # status no actualiza nada


@pytest.fixture(scope="module")
def empty_index(tmp_path_factory: pytest.TempPathFactory) -> RecordIndex:
    root = tmp_path_factory.mktemp("q")
    init_project(root)
    index = RecordIndex(root)
    index.sync()
    return index


@settings(max_examples=300, deadline=None)
@given(text=st.text())
def test_any_user_text_is_a_safe_query(empty_index: RecordIndex, text: str) -> None:
    """Comillas, AND, *, -, : o paréntesis nunca rompen la búsqueda."""
    assert empty_index.search(text).hits == []


def test_cli_query_index_and_doctor(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    where = ["--project", str(project)]

    assert main(["query", "canonica", "--json", *where]) == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == "anchor.query/1"
    assert [hit["title"] for hit in payload["hits"]] == ["Forma canónica de los registros"]

    assert main(["index", "status", *where]) == EXIT_OK
    assert "up to date" in capsys.readouterr().out

    RecordStore(project).save(make_record(n=7, title="Otro"))
    assert main(["index", "status", *where]) == EXIT_INVALID
    assert main(["doctor", str(project)]) == EXIT_OK  # un aviso no es un error
    assert "stale-index" in capsys.readouterr().out

    assert main(["index", "rebuild", *where]) == EXIT_OK
    assert "5 files" in capsys.readouterr().out
