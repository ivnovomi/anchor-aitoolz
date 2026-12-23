"""Ámbitos de los registros: a qué archivos se aplica cada uno.

Un registro dice su ámbito con entradas `code:<patrón>` en `scope`, por
ejemplo `code:src/anchor/store/**`. Sin ninguna, se aplica a todo el
proyecto. Los patrones usan `/`, `*` (dentro de una carpeta), `?` y `**`
(cualquier número de carpetas). Se implementan aquí porque
`PurePath.full_match` no existe hasta Python 3.13.
"""

import re
from functools import cache
from pathlib import Path, PurePosixPath

from anchor.domain.record import Record

CODE_PREFIX = "code:"


def code_patterns(record: Record) -> list[str]:
    return [entry[len(CODE_PREFIX):].strip() for entry in record.scope if entry.startswith(CODE_PREFIX)]


def is_global(record: Record) -> bool:
    """Sin ámbito de código: se aplica a todo el proyecto."""
    return not code_patterns(record)


def normalize(path: str | Path, root: Path) -> str:
    """Ruta relativa a la raíz del proyecto, con `/`. Las rutas fuera del
    proyecto se dejan tal cual (no coincidirán con ningún ámbito)."""
    candidate = Path(path)
    if candidate.is_absolute():
        try:
            candidate = candidate.resolve().relative_to(root.resolve())
        except ValueError:
            return candidate.as_posix()
    text = PurePosixPath(str(candidate).replace("\\", "/")).as_posix()
    return text.removeprefix("./")


@cache
def _regex(pattern: str) -> re.Pattern[str]:
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out))


def matches(pattern: str, path: str) -> bool:
    """`True` si la ruta (relativa, con `/`) está dentro del patrón."""
    pattern = pattern.removeprefix("./").rstrip("/") or "**"
    return _regex(pattern).fullmatch(path) is not None or _regex(pattern + "/**").fullmatch(path) is not None


def _literal_prefix(pattern: str) -> str:
    return re.split(r"[*?]", pattern.removeprefix("./"), maxsplit=1)[0]


def overlaps(a: str, b: str) -> bool:
    """Aproximación: dos patrones se solapan si la parte fija de uno empieza
    por la del otro (`src/anchor/**` y `src/anchor/index/**` se solapan)."""
    pa, pb = _literal_prefix(a), _literal_prefix(b)
    return pa.startswith(pb) or pb.startswith(pa)


def applies_to(record: Record, paths: list[str], patterns: list[str]) -> list[str]:
    """Los patrones del registro que cubren alguna de las rutas o se solapan
    con alguno de los patrones dados (el ámbito de una tarea)."""
    hits = []
    for own in code_patterns(record):
        if any(matches(own, path) for path in paths) or any(overlaps(own, other) for other in patterns):
            hits.append(own)
    return hits
