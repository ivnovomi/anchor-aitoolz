"""Pruebas de la escritura atómica."""

import os
from pathlib import Path

import pytest

from anchor.store.files import write_text_atomic


def test_writes_utf8_with_lf(tmp_path: Path) -> None:
    target = tmp_path / "a.md"

    write_text_atomic(target, "año\nfin\n")

    assert target.read_bytes() == "año\nfin\n".encode()


def test_replaces_existing_file_and_leaves_no_temp(tmp_path: Path) -> None:
    target = tmp_path / "a.md"
    target.write_text("viejo", encoding="utf-8")

    write_text_atomic(target, "nuevo")

    assert target.read_text(encoding="utf-8") == "nuevo"
    assert [p.name for p in tmp_path.iterdir()] == ["a.md"]


def test_creates_missing_folders(tmp_path: Path) -> None:
    target = tmp_path / "records" / "task" / "a.md"

    write_text_atomic(target, "x")

    assert target.read_text(encoding="utf-8") == "x"


def test_failure_keeps_original_and_cleans_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "a.md"
    target.write_text("original", encoding="utf-8")

    def broken_replace(src: object, dst: object) -> None:
        raise OSError("disco lleno (simulado)")

    monkeypatch.setattr(os, "replace", broken_replace)

    with pytest.raises(OSError, match="simulado"):
        write_text_atomic(target, "nuevo")

    assert target.read_text(encoding="utf-8") == "original"
    assert [p.name for p in tmp_path.iterdir()] == ["a.md"]
