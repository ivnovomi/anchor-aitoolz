"""Pruebas de los comandos `anchor check` y `anchor show`."""

import json
from pathlib import Path

import pytest

from anchor.interfaces.cli import EXIT_INVALID, EXIT_OK, EXIT_USAGE, main

EXAMPLES = Path(__file__).parent.parent / "examples"
DECISION = EXAMPLES / "records" / "decision" / "dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1.md"


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


# --- check -------------------------------------------------------------------


def test_check_valid_folder(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "check", str(EXAMPLES / "records"))

    assert code == EXIT_OK
    assert out.count("ok  ") == 2
    assert "2 valid, 0 invalid" in out


def test_check_invalid_folder_reports_every_problem(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "check", str(EXAMPLES / "invalid"))

    assert code == EXIT_INVALID
    assert "0 valid, 3 invalid" in out
    assert "status: Input should be" in out
    assert "importance: Input should be less than or equal to 5" in out
    assert "provenance.actor" in out
    assert "file name must be 'tsk_01MAFD85RM0JETYKEFYKZ01ESM.md'" in out
    assert "anchors are not allowed" in out


def test_check_json(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "check", "--json", str(EXAMPLES))

    data = json.loads(out)
    assert code == EXIT_INVALID
    assert data["schema"] == "anchor.check/1"
    assert (data["valid"], data["invalid"]) == (2, 3)
    assert all(isinstance(f["problems"], list) for f in data["files"])


def test_check_missing_path_is_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = run(capsys, "check", "no/existe")

    assert code == EXIT_USAGE
    assert "path not found" in err


def test_check_unreadable_encoding(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    bad = tmp_path / "bad.md"
    bad.write_bytes(b"---\ntitle: \xff\n---\n")

    code, out, _ = run(capsys, "check", str(bad))

    assert code == EXIT_INVALID
    assert "not valid UTF-8" in out


# --- show --------------------------------------------------------------------


def test_show_renders_fields_and_body(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "show", str(DECISION))

    assert code == EXIT_OK
    assert out.startswith("dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1\nTexto plano como fuente de verdad\n")
    assert "importance  5/5" in out
    assert "constrains -> code:src/anchor/store" in out
    assert "El índice SQLite es derivado" in out


def test_show_json_is_the_record(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "show", "--json", str(DECISION))

    data = json.loads(out)
    assert code == EXIT_OK
    assert data["schema"] == "anchor.record/1"
    assert data["id"] == "dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1"
    assert data["created_at"] == "2026-12-22T15:40:00Z"


def test_show_by_id_finds_the_file_in_the_project(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    run(capsys, "init", str(tmp_path))
    run(capsys, "propose", "memory.decision", "Usar uv", "--project", str(tmp_path))
    [path] = (tmp_path / ".anchor" / "records").rglob("dec_*.md")

    code, out, _ = run(capsys, "show", path.stem, "--project", str(tmp_path))

    assert code == EXIT_OK
    assert out.startswith(f"{path.stem}\nUsar uv\n")


def test_show_unknown_id_or_file_is_a_usage_error(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    run(capsys, "init", str(tmp_path))

    code, _, err = run(capsys, "show", "dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1", "--project", str(tmp_path))

    assert code == EXIT_USAGE
    assert "no record file or ID" in err


def test_show_invalid_record_goes_to_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(capsys, "show", str(EXAMPLES / "invalid" / "tsk_01MAFD85RM0JETYKEFYKZ01ESK.md"))

    assert code == EXIT_INVALID
    assert out == ""
    assert "invalid record" in err


def test_no_command_prints_usage(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = run(capsys)

    assert code == EXIT_USAGE
    assert "usage:" in err


# --- fmt ---------------------------------------------------------------------


def test_fmt_check_reports_without_writing(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    target = tmp_path / DECISION.name
    target.write_bytes(DECISION.read_bytes())
    before = target.read_bytes()

    code, out, _ = run(capsys, "fmt", "--check", str(tmp_path))

    assert code == EXIT_INVALID
    assert "would reformat" in out
    assert target.read_bytes() == before


def test_fmt_rewrites_and_then_is_stable(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    target = tmp_path / DECISION.name
    target.write_bytes(DECISION.read_bytes().replace(b"\n", b"\r\n"))  # como lo guardaría Windows

    code, out, _ = run(capsys, "fmt", str(tmp_path))

    assert code == EXIT_OK
    assert "1 reformatted" in out
    assert b"\r\n" not in target.read_bytes()
    assert "session: null" in target.read_text(encoding="utf-8")

    code, out, _ = run(capsys, "fmt", "--check", str(tmp_path))
    assert code == EXIT_OK
    assert "0 would be reformatted, 1 unchanged" in out


def test_fmt_skips_invalid_records(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "fmt", "--check", str(EXAMPLES / "invalid"))

    assert code == EXIT_INVALID
    assert out.count("FAIL") == 2  # el del nombre de archivo es válido para fmt
    assert "3 invalid" not in out


# --- ciclo de vida -----------------------------------------------------------


def test_lifecycle_from_the_cli(capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANCHOR_ACTOR", "human:tester")
    assert main(["init", str(tmp_path)]) == EXIT_OK
    project = ["--project", str(tmp_path)]
    capsys.readouterr()

    assert main(["propose", "memory.decision", "Usar uv", "--importance", "4", *project]) == EXIT_OK
    record_id = capsys.readouterr().out.split()[1]

    assert main(["review", *project]) == EXIT_OK
    assert record_id in capsys.readouterr().out

    assert main(["accept", record_id, "--reason", "revisado", *project]) == EXIT_OK
    assert "active" in capsys.readouterr().out

    assert main(["review", *project]) == EXIT_OK
    assert "No proposals" in capsys.readouterr().out

    assert main(["accept", record_id, *project]) == EXIT_INVALID  # ya está activo
    assert "expected proposed" in capsys.readouterr().err

    assert main(["log", "--json", *project]) == EXIT_OK
    events = json.loads(capsys.readouterr().out)
    assert [e["kind"] for e in events] == ["record.proposed", "record.accepted"]
    assert {e["actor"] for e in events} == {"human:tester"}
    assert events[1]["data"]["reason"] == "revisado"


def test_cli_usage_errors(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    main(["init", str(tmp_path)])
    capsys.readouterr()
    project = ["--project", str(tmp_path)]

    assert main(["accept", "no-es-un-id", *project]) == EXIT_USAGE
    assert main(["propose", "task.item", "x", "--actor", "robot", *project]) == EXIT_USAGE
    assert main(["propose", "task.item", "x", "--body-file", "no/existe.md", *project]) == EXIT_USAGE
    err = capsys.readouterr().err
    assert "prefix is missing" in err
    assert "invalid actor" in err
    assert "existe.md" in err
