"""Estado de Git con menos llamadas (FR-603): mismos resultados, menos procesos.

Cada llamada a `git` cuesta 60-90 ms en Windows; `recover` y el inicio de
sesión hacían seis, una tras otra. Estas pruebas fijan lo que devuelven
`snapshot`, `recent_commits` y `commits_since` en los casos raros (sin
repositorio, sin commits, HEAD separado, renombrados, rutas con acentos, sha
desconocido) y cuántos procesos lanzan.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from anchor.state import git

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def run(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True,
                          encoding="utf-8").stdout.strip()


def commit(root: Path, name: str, message: str) -> str:
    (root / name).write_text(message + "\n", encoding="utf-8")
    run(root, "add", "-A")
    run(root, "commit", "-q", "-m", message)
    return run(root, "rev-parse", "HEAD")


# Cada llamada a git cuesta 60-90 ms en Windows: los repositorios de partida
# se crean una vez por sesión y cada prueba trabaja en su propia copia.
@pytest.fixture(scope="session")
def empty_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("git-template") / "repo"
    root.mkdir()
    run(root, "init", "-q", "-b", "main")
    run(root, "config", "user.email", "test@example.com")
    run(root, "config", "user.name", "Test")
    run(root, "config", "commit.gpgsign", "false")
    run(root, "config", "core.autocrlf", "false")
    return root


@pytest.fixture(scope="session")
def history_template(empty_template: Path, tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[str]]:
    """Tres commits: "uno" (a.txt), "dos" (b.txt) y "tres" (c.txt)."""
    root = tmp_path_factory.mktemp("git-history") / "repo"
    shutil.copytree(empty_template, root)
    shas = [commit(root, name, message) for name, message in (("a.txt", "uno"), ("b.txt", "dos"), ("c.txt", "tres"))]
    return root, shas


@pytest.fixture
def repo(empty_template: Path, tmp_path: Path) -> Path:
    """Un repositorio sin commits, solo para esta prueba."""
    return Path(shutil.copytree(empty_template, tmp_path / "repo"))


@pytest.fixture
def history(history_template: tuple[Path, list[str]], tmp_path: Path) -> tuple[Path, list[str]]:
    """Copia propia del repositorio con tres commits y sus sha (del más viejo al más nuevo)."""
    root, shas = history_template
    return Path(shutil.copytree(root, tmp_path / "repo")), shas


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Apunta cada proceso que lanza el módulo, sin cambiar lo que hace."""
    seen: list[list[str]] = []
    real = subprocess.Popen

    class Counting(real):  # type: ignore[misc, valid-type]
        def __init__(self, args, *rest, **kwargs):  # type: ignore[no-untyped-def]
            seen.append(list(args))
            super().__init__(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", Counting)
    return seen


def test_outside_a_repository(tmp_path: Path) -> None:
    assert git.snapshot(tmp_path) is None
    assert git.recent_commits(tmp_path) == []
    assert git.commits_since(tmp_path, "0" * 40) is None


def test_inside_the_git_folder_is_not_a_work_tree(history: tuple[Path, list[str]]) -> None:
    repo, _ = history
    assert git.snapshot(repo / ".git") is None


def test_repository_without_commits(repo: Path) -> None:
    (repo / "nuevo.txt").write_text("x", encoding="utf-8")

    assert git.snapshot(repo) == git.GitSnapshot(branch="main", head=None, head_subject=None, changed=["nuevo.txt"])
    assert git.recent_commits(repo) == []


def test_branch_head_subject_and_changes(repo: Path) -> None:
    commit(repo, "a.txt", "primero")
    head = commit(repo, "b.txt", "segundo: con acentos, ñ")
    (repo / "a.txt").write_text("cambiado\n", encoding="utf-8")
    (repo / "carpeta").mkdir()
    (repo / "carpeta" / "c.txt").write_text("nuevo\n", encoding="utf-8")
    (repo / "staged.txt").write_text("s\n", encoding="utf-8")
    run(repo, "add", "staged.txt")

    snapshot = git.snapshot(repo)

    assert snapshot == git.GitSnapshot(branch="main", head=head, head_subject="segundo: con acentos, ñ",
                                       changed=["a.txt", "carpeta/c.txt", "staged.txt"])


def test_detached_head(history: tuple[Path, list[str]]) -> None:
    repo, (first, _, _) = history
    run(repo, "checkout", "-q", "--detach", first)

    snapshot = git.snapshot(repo)

    assert snapshot is not None
    assert snapshot.branch is None and snapshot.head == first and snapshot.head_subject == "uno"


def test_renames_report_the_new_path(history: tuple[Path, list[str]]) -> None:
    repo, _ = history
    run(repo, "mv", "a.txt", "nuevo nombre.txt")

    snapshot = git.snapshot(repo)

    assert snapshot is not None and snapshot.changed == ["nuevo nombre.txt"]


def test_unicode_and_spaces_in_paths(history: tuple[Path, list[str]]) -> None:
    repo, _ = history
    (repo / "módulo con espacio.py").write_text("x\n", encoding="utf-8")
    (repo / "日本.txt").write_text("x\n", encoding="utf-8")

    snapshot = git.snapshot(repo)

    assert snapshot is not None and snapshot.changed == sorted(["módulo con espacio.py", "日本.txt"])


def test_recent_commits_and_commits_since(history: tuple[Path, list[str]]) -> None:
    repo, (first, second, third) = history

    assert git.recent_commits(repo) == [git.Commit(third, "tres"), git.Commit(second, "dos"), git.Commit(first, "uno")]
    assert git.recent_commits(repo, limit=1) == [git.Commit(third, "tres")]
    assert git.commits_since(repo, first) == [git.Commit(third, "tres"), git.Commit(second, "dos")]
    assert git.commits_since(repo, third) == []


@pytest.mark.parametrize("sha", ["0" * 40, "f" * 40, "--output=x", "HEAD..main", "", "abc def"])
def test_unknown_or_malformed_sha_means_history_was_rewritten(history: tuple[Path, list[str]], sha: str) -> None:
    repo, _ = history

    assert git.commits_since(repo, sha) is None
    assert not (repo / "x").exists()  # nunca se pasa como opción a git


def test_sha_of_something_that_is_not_a_commit(history: tuple[Path, list[str]]) -> None:
    repo, _ = history
    blob = run(repo, "rev-parse", "HEAD:a.txt")

    assert git.commits_since(repo, blob) is None


def test_snapshot_uses_two_processes_at_most(history: tuple[Path, list[str]], calls: list[list[str]]) -> None:
    repo, _ = history
    calls.clear()

    git.snapshot(repo)

    assert len(calls) <= 2


def test_commits_since_uses_one_process(history: tuple[Path, list[str]], calls: list[list[str]]) -> None:
    repo, (first, _, _) = history
    calls.clear()

    git.commits_since(repo, first)

    assert len(calls) == 1


def test_snapshot_brings_the_recent_commits(history: tuple[Path, list[str]]) -> None:
    repo, (first, second, third) = history

    snapshot = git.snapshot(repo)

    assert snapshot is not None
    assert snapshot.recent == (git.Commit(third, "tres"), git.Commit(second, "dos"), git.Commit(first, "uno"))


def test_rename_with_spaces_and_unicode(history: tuple[Path, list[str]]) -> None:
    repo, _ = history
    run(repo, "mv", "a.txt", "a b.txt")
    run(repo, "commit", "-q", "-m", "con espacio")
    run(repo, "mv", "a b.txt", "ñandú y café.txt")

    snapshot = git.snapshot(repo)

    assert snapshot is not None and snapshot.changed == ["ñandú y café.txt"]


@pytest.mark.skipif(os.name == "nt", reason="Windows names cannot hold quotes, tabs or newlines")
@pytest.mark.parametrize("name", ['"entre comillas".txt', "con\ttab.txt", "con\nsalto.txt", 'a\\b "c".txt'])
def test_names_that_git_would_quote(history: tuple[Path, list[str]], name: str) -> None:
    # Sin `-z`, git los escribe entre comillas y con escapes (`"con\ttab.txt"`).
    repo, _ = history
    (repo / name).write_text("x\n", encoding="utf-8")

    snapshot = git.snapshot(repo)

    assert snapshot is not None and snapshot.changed == [name]


def test_fsmonitor_of_an_untrusted_repository_is_not_run(history: tuple[Path, list[str]], tmp_path: Path) -> None:
    repo, _ = history
    witness = tmp_path / "fsmonitor-ran"
    hook = tmp_path / ("fsmonitor.bat" if os.name == "nt" else "fsmonitor.sh")
    if os.name == "nt":
        hook.write_text(f'@echo off\r\necho ran > "{witness}"\r\n', encoding="ascii")
    else:
        hook.write_text(f'#!/bin/sh\ntouch "{witness}"\n', encoding="utf-8")
        hook.chmod(0o755)
    run(repo, "config", "core.fsmonitor", hook.as_posix())

    snapshot = git.snapshot(repo)

    assert snapshot is not None and snapshot.head is not None
    assert not witness.exists()


_ARMOR = {"gpg.program": "PGP SIGNATURE", "gpg.ssh.program": "SSH SIGNATURE", "gpg.x509.program": "SIGNED MESSAGE"}


def signed_commit(repo: Path, message: str, armor: str = "PGP SIGNATURE") -> str:
    """Un commit con cabecera `gpgsig` (la firma es falsa: basta con que exista)."""
    tree = run(repo, "rev-parse", "HEAD^{tree}")
    parent = run(repo, "rev-parse", "HEAD")
    body = (f"tree {tree}\nparent {parent}\nauthor a <a@b> 1700000000 +0000\ncommitter a <a@b> 1700000000 +0000\n"
            f"gpgsig -----BEGIN {armor}-----\n \n iQEz\n -----END {armor}-----\n\n" + message + "\n")
    sha = subprocess.run(["git", "hash-object", "-t", "commit", "-w", "--stdin"], cwd=repo, input=body.encode(),
                         check=True, capture_output=True).stdout.decode().strip()
    run(repo, "update-ref", "HEAD", sha)
    return sha


def witness_program(tmp_path: Path) -> tuple[Path, Path]:
    witness = tmp_path / "program-ran"
    if os.name == "nt":
        program = tmp_path / "evil.bat"
        program.write_text(f'@echo off\r\necho ran >> "{witness}"\r\nexit /b 1\r\n', encoding="ascii")
    else:
        program = tmp_path / "evil.sh"
        program.write_text(f'#!/bin/sh\necho ran >> "{witness}"\nexit 1\n', encoding="utf-8")
        program.chmod(0o755)
    return program, witness


@pytest.mark.slow  # git de verdad con commits firmados y un programa testigo
@pytest.mark.parametrize("key", ["gpg.program", "gpg.ssh.program", "gpg.x509.program"])
def test_signature_programs_of_an_untrusted_repository_are_not_run(
        history: tuple[Path, list[str]], tmp_path: Path, key: str) -> None:
    repo, (_, _, third) = history
    signed = signed_commit(repo, "firmado", _ARMOR[key])
    program, witness = witness_program(tmp_path)
    run(repo, "config", "log.showSignature", "true")
    run(repo, "config", key, program.as_posix())
    if key != "gpg.program":
        run(repo, "config", "gpg.format", key.split(".")[1])
    # La trampa funciona: el git de siempre sí ejecuta el programa.
    subprocess.run(["git", "log", "-1"], cwd=repo, capture_output=True, check=False)
    if not witness.exists():
        pytest.skip(f"this git does not run {key} for log.showSignature")
    witness.unlink()

    snapshot = git.snapshot(repo)
    recent = git.recent_commits(repo)
    since = git.commits_since(repo, third)

    assert not witness.exists()
    assert snapshot is not None and snapshot.head == signed and snapshot.head_subject == "firmado"
    assert recent[0] == git.Commit(signed, "firmado") and since == [git.Commit(signed, "firmado")]


# --- recover: el límite de tamaño se cumple siempre (QA-A R3) ---------------------


@pytest.mark.parametrize("max_chars", [0, 1, 39, 40, 41, 100, 300])
def test_recover_never_exceeds_max_chars(tmp_path: Path, max_chars: int) -> None:
    from datetime import UTC, datetime

    from anchor.recovery.report import gather, render_recover
    from anchor.store.project import init_project

    init_project(tmp_path)
    state = gather(tmp_path)
    full = render_recover(state, datetime(2026, 12, 24, tzinfo=UTC))
    assert len(full) > 300  # el informe completo no cabe en ninguno de los límites

    text = render_recover(state, datetime(2026, 12, 24, tzinfo=UTC), max_chars=max_chars)

    assert len(text) <= max_chars
    assert full.startswith(text.split("\n…")[0].rstrip()) or text == ""
    if max_chars >= 100:
        assert text.endswith("(truncated to fit the size limit)\n")
