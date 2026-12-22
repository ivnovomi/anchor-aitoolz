"""Estado del repositorio con el CLI `git` (FR-603).

Solo lee: nunca cambia el repositorio. Si Git no está instalado o la carpeta
no es un repositorio, las funciones devuelven `None` o listas vacías: ANCHOR
funciona igual, solo que sin esa información.
"""

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

_TIMEOUT_SECONDS = 10


@dataclass(frozen=True)
class GitSnapshot:
    branch: str | None  # None con HEAD separado
    head: str | None  # None en un repositorio sin commits
    head_subject: str | None
    changed: list[str]  # archivos con cambios sin commit (staged, unstaged o nuevos)


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str


def snapshot(root: Path) -> GitSnapshot | None:
    if _git(root, "rev-parse", "--is-inside-work-tree") != "true":
        return None
    branch = _git(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    head = _git(root, "rev-parse", "--verify", "--quiet", "HEAD")
    subject = _git(root, "log", "-1", "--format=%s") if head else None
    return GitSnapshot(branch=branch, head=head, head_subject=subject, changed=_changed_files(root))


def commits_since(root: Path, sha: str, limit: int = 50) -> list[Commit] | None:
    """Commits de `sha` (excluido) a HEAD. `None` si `sha` ya no existe."""
    if _git(root, "cat-file", "-e", f"{sha}^{{commit}}") is None:
        return None
    output = _git(root, "log", f"--max-count={limit}", "--format=%H%x09%s", f"{sha}..HEAD")
    if not output:
        return []
    return [Commit(*line.split("\t", 1)) for line in output.splitlines()]


def recent_commits(root: Path, limit: int = 5) -> list[Commit]:
    output = _git(root, "log", f"--max-count={limit}", "--format=%H%x09%s")
    if not output:
        return []
    return [Commit(*line.split("\t", 1)) for line in output.splitlines()]


def files_changed_since(root: Path, sha: str) -> list[str]:
    """Archivos que difieren entre `sha` y HEAD (sin contar lo no commiteado)."""
    output = _git(root, "diff", "--name-only", f"{sha}..HEAD")
    return output.splitlines() if output else []


def _changed_files(root: Path) -> list[str]:
    output = _git(root, "status", "--porcelain=v1", "--untracked-files=all", strip=False)
    if not output:
        return []
    files = []
    for line in output.splitlines():
        path = line[3:]
        if " -> " in path:  # renombrado: "viejo -> nuevo"
            path = path.split(" -> ", 1)[1]
        files.append(path.strip('"'))
    return sorted(files)


def _git(root: Path, *args: str, strip: bool = True) -> str | None:
    """Ejecuta git y devuelve su salida, o None si falla o no existe."""
    executable = shutil.which("git")
    if executable is None:
        return None
    try:
        result = subprocess.run(
            [executable, "-c", "core.quotepath=off", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() if strip else result.stdout.rstrip("\n")
