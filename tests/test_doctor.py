"""Pruebas de `anchor doctor` sobre un proyecto real en disco."""

import json
from pathlib import Path

import pytest
from helpers import make_id, make_record

from anchor.interfaces.cli import EXIT_INVALID, EXIT_OK, EXIT_USAGE, main
from anchor.store.doctor import run_doctor
from anchor.store.project import init_project, records_dir
from anchor.store.record_store import RecordStore


@pytest.fixture
def project(tmp_path: Path) -> Path:
    init_project(tmp_path)
    return tmp_path


def test_store_saves_in_family_folder(project: Path) -> None:
    record = make_record("task.item", n=1)

    path = RecordStore(project).save(record)

    assert path == records_dir(project) / "task" / f"{record.id}.md"
    assert RecordStore(project).load_all()[0].record == record


def test_clean_project(project: Path) -> None:
    store = RecordStore(project)
    store.save(make_record(n=1))
    store.save(make_record("task.item", n=2))

    report = run_doctor(project)

    assert (report.files, report.valid, report.findings) == (2, 2, [])


def test_wrong_location_and_invalid_file(project: Path) -> None:
    record = make_record(n=1)
    correct = RecordStore(project).save(record)
    misplaced = records_dir(project) / "task" / correct.name  # copia en la carpeta equivocada
    misplaced.write_bytes(correct.read_bytes())
    (records_dir(project) / "memory" / "roto.md").write_text("no es un registro", encoding="utf-8")

    report = run_doctor(project)

    found = sorted(f.issue.code for f in report.findings)
    assert found == ["duplicate-id", "invalid-record", "wrong-location"]


def test_cli_doctor_output_and_exit_codes(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    RecordStore(project).save(make_record(n=1, supersedes=[make_id(n=50)]))

    code = main(["doctor", str(project)])
    out = capsys.readouterr().out

    assert code == EXIT_INVALID
    assert "[broken-reference]" in out
    assert "1 errors, 0 warnings" in out

    code = main(["doctor", "--json", str(project / ".anchor" / "records")])  # desde una subcarpeta
    data = json.loads(capsys.readouterr().out)
    assert data["schema"] == "anchor.doctor/1"
    assert data["findings"][0]["code"] == "broken-reference"
    assert data["findings"][0]["path"].startswith(".anchor/records/memory/")


def test_cli_doctor_ok(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["doctor", str(project)]) == EXIT_OK
    assert "No problems found." in capsys.readouterr().out


def test_cli_doctor_outside_project(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["doctor", str(tmp_path)]) == EXIT_USAGE
    assert "run `anchor init`" in capsys.readouterr().err


def test_cli_init_twice(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["init", str(tmp_path)]) == EXIT_OK
    assert "ANCHOR project ready" in capsys.readouterr().out

    assert main(["init", str(tmp_path)]) == EXIT_OK
    assert "Nothing to do" in capsys.readouterr().out
