"""El directorio `.anchor/` de un proyecto (§7.1 de la especificación).

`init_project` crea lo que falte y nunca sobrescribe lo que ya existe (FR-001).
`find_project_root` busca `.anchor/` hacia arriba, como hace Git con `.git/`.
"""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from anchor.store.files import write_text_atomic

ANCHOR_DIR = ".anchor"
CONFIG_FILE = "anchor.toml"
SCHEMA_VERSION = 1

# Carpetas de registros: una por familia de `type` (memory.*, task.*...).
RECORD_FAMILIES = ("memory", "research", "policy", "task", "checkpoint")

_CONFIG_TEMPLATE = f"""\
# Configuración de ANCHOR para este proyecto.
# Este archivo se versiona en Git junto con records/.
schema_version = {SCHEMA_VERSION}
"""

_GITIGNORE_TEMPLATE = """\
# Generado por `anchor init`. Datos derivados o locales, no se versionan.
cache/
snapshots/
quarantine/
"""


class ProjectError(Exception):
    """El proyecto no existe o su configuración no es válida."""


@dataclass
class InitReport:
    created: list[Path] = field(default_factory=list)
    kept: list[Path] = field(default_factory=list)


def anchor_dir(root: Path) -> Path:
    return root / ANCHOR_DIR


def records_dir(root: Path) -> Path:
    return anchor_dir(root) / "records"


def init_project(root: Path) -> InitReport:
    """Crea la estructura de `.anchor/` en `root`. Es idempotente."""
    report = InitReport()
    base = anchor_dir(root)

    folders = [base, records_dir(root), *(records_dir(root) / f for f in RECORD_FAMILIES), base / "events"]
    for folder in folders:
        if folder.is_dir():
            report.kept.append(folder)
        else:
            folder.mkdir(parents=True)
            report.created.append(folder)

    for path, content in [(base / CONFIG_FILE, _CONFIG_TEMPLATE), (base / ".gitignore", _GITIGNORE_TEMPLATE)]:
        if path.exists():
            report.kept.append(path)
        else:
            write_text_atomic(path, content)
            report.created.append(path)

    return report


def find_project_root(start: Path) -> Path | None:
    """Primera carpeta, desde `start` hacia arriba, que contiene `.anchor/`."""
    current = start.resolve()
    for folder in [current, *current.parents]:
        if anchor_dir(folder).is_dir():
            return folder
    return None


def load_config(root: Path) -> dict[str, object]:
    """Lee `anchor.toml` y comprueba la versión de esquema."""
    path = anchor_dir(root) / CONFIG_FILE
    try:
        config = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ProjectError(f"missing {path.as_posix()}; run `anchor init`") from None
    except tomllib.TOMLDecodeError as error:
        raise ProjectError(f"invalid {path.as_posix()}: {error}") from None

    version = config.get("schema_version")
    if version != SCHEMA_VERSION:
        raise ProjectError(
            f"unsupported schema_version {version!r} in {path.as_posix()} "
            f"(this ANCHOR supports {SCHEMA_VERSION})"
        )
    return config
