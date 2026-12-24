"""Estado del repositorio con el CLI `git` (FR-603).

Solo lee: nunca cambia el repositorio. Si Git no está instalado o la carpeta
no es un repositorio, las funciones devuelven `None` o listas vacías: ANCHOR
funciona igual, solo que sin esa información.
"""

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

_TIMEOUT_SECONDS = 10


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str


@dataclass(frozen=True)
class GitSnapshot:
    branch: str | None  # None con HEAD separado
    head: str | None  # None en un repositorio sin commits
    head_subject: str | None
    changed: list[str]  # archivos con cambios sin commit (staged, unstaged o nuevos)
    # Los últimos commits, del más nuevo al más viejo (`RECENT_LIMIT`): salen
    # de la misma llamada a `git log` que da el asunto de HEAD.
    recent: tuple[Commit, ...] = field(default=(), compare=False)


RECENT_LIMIT = 5
# Un sha completo (SHA-1 o SHA-256). Lo que venga de los eventos se comprueba
# antes de pasarlo a git: así nunca puede leerse como una opción (`--output=…`).
_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_LOG_FORMAT = "--format=%H%x09%s"


def snapshot(root: Path) -> GitSnapshot | None:
    """Rama, HEAD, cambios sin commit y últimos commits.

    Son dos procesos a la vez: `git status --porcelain=v2 --branch` (rama,
    HEAD y archivos) y `git log` (asunto de HEAD y últimos commits). Antes
    eran seis, uno tras otro, y cada uno cuesta 60-90 ms en Windows.
    `status` falla fuera de un árbol de trabajo (también dentro de `.git`):
    entonces no hay repositorio.
    """
    status, log = _git_parallel(
        root,
        ["status", "--porcelain=v2", "--branch", "--untracked-files=all", "-z"],
        ["log", f"--max-count={RECENT_LIMIT}", _LOG_FORMAT],
    )
    if status is None:
        return None
    branch: str | None = None
    head: str | None = None
    changed: list[str] = []
    # Con `-z` cada entrada acaba en NUL y las rutas van tal cual, sin
    # comillas ni escapes: un nombre con comillas, tabuladores o saltos de
    # línea se lee bien. En un renombrado, la ruta vieja es la entrada siguiente.
    entries = iter(status.split("\0"))
    for line in entries:
        if line.startswith("2 "):
            next(entries, None)
        if line.startswith("# branch.oid "):
            oid = line.removeprefix("# branch.oid ")
            head = None if oid == "(initial)" else oid
        elif line.startswith("# branch.head "):
            name = line.removeprefix("# branch.head ")
            branch = None if name == "(detached)" else name
        elif not line.startswith("#"):
            path = _status_path(line)
            if path is not None:
                changed.append(path)
    recent = tuple(_commits(log)) if head else ()
    subject = recent[0].subject if recent and recent[0].sha == head else None
    return GitSnapshot(branch=branch, head=head, head_subject=subject, changed=sorted(changed), recent=recent)


def _status_path(line: str) -> str | None:
    """La ruta (la nueva, si se renombró) de una entrada de `--porcelain=v2 -z`."""
    kind = line[:1]
    if kind in ("?", "!"):
        path = line[2:]
    elif kind == "1":  # cambio normal: 8 campos y la ruta
        path = line.split(" ", 8)[-1]
    elif kind == "2":  # renombrado o copiado: 9 campos y la ruta nueva
        path = line.split(" ", 9)[-1]
    elif kind == "u":  # sin fusionar: 10 campos y la ruta
        path = line.split(" ", 10)[-1]
    else:
        return None
    return path or None


def commits_since(root: Path, sha: str, limit: int = 50) -> list[Commit] | None:
    """Commits de `sha` (excluido) a HEAD. `None` si `sha` ya no existe.

    Una sola llamada: si `sha` no es un commit de este repositorio, `git log`
    falla, y eso basta (antes se preguntaba primero con `git cat-file`).
    `^{commit}` hace que falle también con el sha de algo que no es un commit."""
    if not _SHA.fullmatch(sha):
        return None
    output = _git(root, "log", f"--max-count={limit}", _LOG_FORMAT, f"{sha}^{{commit}}..HEAD")
    if output is None:
        return None
    return _commits(output)


def recent_commits(root: Path, limit: int = RECENT_LIMIT) -> list[Commit]:
    return _commits(_git(root, "log", f"--max-count={limit}", _LOG_FORMAT))


def files_changed_since(root: Path, sha: str) -> list[str]:
    """Archivos que difieren entre `sha` y HEAD (sin contar lo no commiteado)."""
    if not _SHA.fullmatch(sha):
        return []
    output = _git(root, "diff", "--name-only", f"{sha}..HEAD")
    return output.splitlines() if output else []


def _commits(output: str | None) -> list[Commit]:
    if not output:
        return []
    return [Commit(*line.split("\t", 1)) for line in output.strip().splitlines() if "\t" in line]


_SAFE_CONFIG = (
    "-c", "core.quotepath=off",
    "-c", "core.fsmonitor=false",
    "-c", "log.showSignature=false",
    # Por si algo pidiera verificar igualmente: sin programa, git solo avisa.
    "-c", "gpg.program=",
    "-c", "gpg.ssh.program=",
    "-c", "gpg.x509.program=",
)


def _command(args: list[str]) -> list[str] | None:
    executable = shutil.which("git")
    # El árbol de trabajo puede no ser de fiar, y su `.git/config` puede hacer
    # que una orden de solo lectura ejecute un programa: `core.fsmonitor` en
    # `git status`; `log.showSignature` con `gpg.program` (o sus variantes
    # ssh y x509) en `git log`, ante un commit firmado. Se anulan aquí.
    return None if executable is None else [executable, *_SAFE_CONFIG, *args]


def _git(root: Path, *args: str, strip: bool = True) -> str | None:
    """Ejecuta git y devuelve su salida, o None si falla o no existe."""
    output = _git_parallel(root, list(args))[0]
    if output is None:
        return None
    return output.strip() if strip else output


def _git_parallel(root: Path, *commands: list[str]) -> list[str | None]:
    """Lanza varios `git` a la vez y devuelve la salida de cada uno (None si
    falló). Esperar a todos juntos cuesta lo que el más lento, no la suma."""
    started: list[subprocess.Popen[str] | None] = []
    for args in commands:
        command = _command(args)
        try:
            started.append(None if command is None else subprocess.Popen(
                command, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace",
            ))
        except OSError:
            started.append(None)
    results: list[str | None] = []
    for process in started:
        if process is None:
            results.append(None)
            continue
        try:
            stdout, _ = process.communicate(timeout=_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            results.append(None)
            continue
        results.append(stdout.rstrip("\n") if process.returncode == 0 else None)
    return results
