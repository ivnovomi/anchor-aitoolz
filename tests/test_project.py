"""Pruebas de `anchor init`, la búsqueda del proyecto y `anchor.toml`."""

from pathlib import Path

import pytest

from anchor.store.project import (
    RECORD_FAMILIES,
    ProjectError,
    anchor_dir,
    find_project_root,
    init_project,
    load_config,
)


def test_init_creates_structure(tmp_path: Path) -> None:
    report = init_project(tmp_path)

    base = anchor_dir(tmp_path)
    assert (base / "anchor.toml").is_file()
    assert "cache/" in (base / ".gitignore").read_text(encoding="utf-8")
    for family in RECORD_FAMILIES:
        assert (base / "records" / family).is_dir()
    assert report.kept == []
    assert load_config(tmp_path)["schema_version"] == 1


def test_init_never_overwrites(tmp_path: Path) -> None:
    init_project(tmp_path)
    config = anchor_dir(tmp_path) / "anchor.toml"
    config.write_text("schema_version = 1\n# mío\n", encoding="utf-8")

    report = init_project(tmp_path)

    assert report.created == []
    assert config.read_text(encoding="utf-8").endswith("# mío\n")


def test_init_completes_missing_parts(tmp_path: Path) -> None:
    init_project(tmp_path)
    (anchor_dir(tmp_path) / "records" / "task").rmdir()

    report = init_project(tmp_path)

    assert report.created == [anchor_dir(tmp_path) / "records" / "task"]


def test_find_project_root_walks_up(tmp_path: Path) -> None:
    init_project(tmp_path)
    deep = tmp_path / "src" / "pkg"
    deep.mkdir(parents=True)

    assert find_project_root(deep) == tmp_path.resolve()


def test_find_project_root_none_outside_project(tmp_path: Path) -> None:
    assert find_project_root(tmp_path) is None


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("schema_version = 2\n", "unsupported schema_version 2"),
        ("nada = 1\n", "unsupported schema_version None"),
        ("schema_version = \n", "invalid"),
    ],
)
def test_load_config_errors(tmp_path: Path, content: str, reason: str) -> None:
    init_project(tmp_path)
    (anchor_dir(tmp_path) / "anchor.toml").write_text(content, encoding="utf-8")

    with pytest.raises(ProjectError, match=reason):
        load_config(tmp_path)


def test_load_config_missing(tmp_path: Path) -> None:
    anchor_dir(tmp_path).mkdir()

    with pytest.raises(ProjectError, match="run `anchor init`"):
        load_config(tmp_path)
