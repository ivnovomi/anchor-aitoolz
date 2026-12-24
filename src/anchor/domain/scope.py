"""Reglas puras de las entradas `code:` de `scope` (§7.3, FR-104).

Normalizan rutas y patrones y dicen qué está mal escrito. Están en el
dominio, sin E/S, para que las usen igual `doctor` (almacén), el motor de
contexto y el servicio que valida las propuestas, sin que el almacén dependa
del motor de contexto. La comparación de rutas con patrones está en
`anchor.context.scope`, que reexporta todo esto.
"""

import posixpath
import re
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import Protocol

CODE_PREFIX = "code:"
SYMBOL_SEPARATOR = "::"


def clean(text: str) -> str:
    """`\\` → `/`, sin `.` ni `..` (`posixpath.normpath`) y sin `./` delante."""
    text = text.strip().replace("\\", "/")
    if not text:
        return ""
    return posixpath.normpath(text).removeprefix("./")


def is_absolute(text: str) -> bool:
    return text.startswith("/") or bool(re.match(r"^[A-Za-z]:", text))


def escapes(text: str) -> bool:
    """`True` si la ruta (ya limpia) sale de la raíz del proyecto."""
    return text == ".." or text.startswith("../")


def _file_part(pattern: str) -> str:
    return pattern.strip().replace("\\", "/").split(SYMBOL_SEPARATOR, 1)[0].strip()


def _dot_dot_after_wildcard(text: str) -> bool:
    """`src/**/../x`: `..` detrás de un comodín no se puede resolver
    (no se sabe de qué carpeta sube), así que el patrón no vale."""
    wildcard = False
    for part in text.split("/"):
        if part == ".." and wildcard:
            return True
        wildcard = wildcard or "*" in part or "?" in part
    return False


def normalize_pattern(pattern: str) -> str | None:
    """Patrón listo para comparar, o `None` si nunca puede coincidir:
    vacío (`code:`, `code:::f`), absoluto, fuera del proyecto o con `..` tras
    un comodín. Una ruta vacía no es "todo el proyecto": para eso se deja el
    registro sin entradas `code:`. `pattern_problems` señala todos estos."""
    text = _file_part(pattern)
    if is_absolute(text) or _dot_dot_after_wildcard(text):
        return None
    cleaned = clean(text)
    if cleaned in ("", ".") or escapes(cleaned):
        return None
    return cleaned


def pattern_problems(entry: str) -> list[str]:
    """Lo que está mal en una entrada de `scope` (para `doctor` y al proponer).
    Solo se revisan las entradas `code:`; las demás son texto libre."""
    if not entry.startswith(CODE_PREFIX):
        return []
    raw = entry[len(CODE_PREFIX):]
    path = _file_part(raw)
    problems = []
    if "\\" in raw:
        problems.append(f"{entry!r} uses '\\'; write paths with '/'")
    if clean(path) in ("", "."):
        problems.append(f"{entry!r} has an empty path; leave out the code: entry to apply to the whole project")
    elif is_absolute(path):
        problems.append(f"{entry!r} is an absolute path; use a path relative to the project")
    elif _dot_dot_after_wildcard(path):
        problems.append(f"{entry!r} has '..' after a wildcard; it can never match")
    elif escapes(clean(path)):
        problems.append(f"{entry!r} points outside the project")
    if "***" in path:
        problems.append(f"{entry!r} has '***'; use '*' (one folder) or '**' (any folders)")
    return problems


class HasScope(Protocol):
    """Lo único que se necesita de un registro: su `scope` (vale un `Record`
    o lo que lea la ruta rápida del hook sin Pydantic)."""

    @property
    def scope(self) -> Sequence[str]: ...


# --- comparación de rutas con patrones -------------------------------------------
#
# Sin expresiones regulares: un patrón con muchos `*` hacía que el `re` con
# retroceso tardara un tiempo exponencial. Se simula un autómata (conjunto de
# estados), lineal en la longitud de la ruta. Puro (sin Pydantic), para que lo
# use también la ruta rápida del hook de antes de editar.


def normalize(path: str | Path, root: Path) -> str:
    """Ruta relativa a la raíz del proyecto, con `/` y sin `.` ni `..`.

    Las rutas fuera del proyecto se devuelven igualmente (absolutas o con
    `../` delante), y `matches` nunca las da por cubiertas."""
    text = str(path).replace("\\", "/")
    candidate = Path(text)
    if candidate.is_absolute():
        try:
            text = candidate.resolve().relative_to(root.resolve()).as_posix()
        except (ValueError, OSError):
            return candidate.as_posix()
    return clean(text)


def matches(pattern: str, path: str) -> bool:
    """`True` si la ruta (relativa al proyecto) está dentro del patrón. La
    ruta se normaliza aquí también: `src/../x.py` es `x.py`."""
    normalized = normalize_pattern(pattern)
    path = clean(path)
    if normalized is None or is_absolute(path) or escapes(path):
        return False
    return _run(_tokens(normalized), path) or _run(_tokens(normalized + "/**"), path)


def _literal_prefix(pattern: str) -> str:
    return re.split(r"[*?]", pattern, maxsplit=1)[0]


def overlaps(a: str, b: str) -> bool:
    """Aproximación: dos patrones se solapan si la parte fija de uno empieza
    por la del otro (`src/anchor/**` y `src/anchor/index/**` se solapan)."""
    na, nb = normalize_pattern(a), normalize_pattern(b)
    if na is None or nb is None:
        return False
    pa, pb = _literal_prefix(na), _literal_prefix(nb)
    return pa.startswith(pb) or pb.startswith(pa)


# Piezas de un patrón: un carácter literal, `?`, `*` (sin cruzar `/`),
# `**` (cualquier cosa) y `**/` (nada, o cualquier cosa que acabe en `/`).
_LITERAL, _ONE, _STAR, _ANY, _DIRS = range(5)


@cache
def _tokens(pattern: str) -> tuple[tuple[int, str], ...]:
    out: list[tuple[int, str]] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append((_DIRS, ""))
            i += 3
        elif pattern.startswith("**", i):
            out.append((_ANY, ""))
            i += 2
        elif pattern[i] == "*":
            out.append((_STAR, ""))
            i += 1
        elif pattern[i] == "?":
            out.append((_ONE, ""))
            i += 1
        else:
            out.append((_LITERAL, pattern[i]))
            i += 1
    return tuple(out)


def _run(tokens: tuple[tuple[int, str], ...], path: str) -> bool:
    """Simula el autómata del patrón sobre la ruta completa.

    Un estado es `(i, dentro)`: la pieza `i` por comparar y, solo para `**/`,
    si ya se ha consumido algo de ella (entonces tiene que acabar en `/`).
    """
    end = len(tokens)

    def closure(states: set[tuple[int, bool]]) -> set[tuple[int, bool]]:
        pending = list(states)
        while pending:
            i, inside = pending.pop()
            # `*`, `**` y `**/` pueden no consumir nada.
            if not inside and i < end and tokens[i][0] in (_STAR, _ANY, _DIRS) and (i + 1, False) not in states:
                states.add((i + 1, False))
                pending.append((i + 1, False))
        return states

    states = closure({(0, False)})
    for char in path:
        following: set[tuple[int, bool]] = set()
        for i, inside in states:
            if i == end:
                continue
            kind, literal = tokens[i]
            if kind == _LITERAL:
                if char == literal:
                    following.add((i + 1, False))
            elif kind == _ONE:
                if char != "/":
                    following.add((i + 1, False))
            elif kind == _STAR:
                if char != "/":
                    following.add((i, False))
            elif kind == _ANY:
                following.add((i, False))
            else:  # _DIRS
                following.add((i, True))
                if char == "/":
                    following.add((i + 1, False))
        if not following:
            return False
        states = closure(following)
    return (end, False) in states


# --- ámbito de un registro ---------------------------------------------------------


def code_patterns(record: HasScope) -> list[str]:
    """Patrones de archivo del registro, ya normalizados (sin `::símbolo`)."""
    patterns = []
    for entry in record.scope:
        if entry.startswith(CODE_PREFIX):
            pattern = normalize_pattern(entry[len(CODE_PREFIX):])
            if pattern is not None:
                patterns.append(pattern)
    return patterns


def is_global(record: HasScope) -> bool:
    """Sin ámbito de código: se aplica a todo el proyecto."""
    return not any(entry.startswith(CODE_PREFIX) for entry in record.scope)


def applies_to(record: HasScope, paths: list[str], patterns: list[str]) -> list[str]:
    """Los patrones del registro que cubren alguna de las rutas o se solapan
    con alguno de los patrones dados (el ámbito de una tarea)."""
    hits = []
    for own in code_patterns(record):
        if any(matches(own, path) for path in paths) or any(overlaps(own, other) for other in patterns):
            hits.append(own)
    return hits
