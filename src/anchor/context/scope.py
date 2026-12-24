"""Ámbitos de los registros: a qué archivos se aplica cada uno.

Un registro dice su ámbito con entradas `code:<patrón>` en `scope`, por
ejemplo `code:src/anchor/store/**`. Sin ninguna, se aplica a todo el
proyecto. Los patrones usan `/`, `*` (dentro de una carpeta), `?` y `**`
(cualquier número de carpetas). Una entrada `code:<ruta>::<símbolo>`
(FR-104) se aplica al archivo `<ruta>`.

La normalización es la misma para rutas y patrones por igual: `\\` pasa a
`/`, se quitan `./` y `..` (`posixpath.normpath`) y lo que sale de la raíz
del proyecto no coincide con nada.

Todo está en `anchor.domain.scope` (puro, sin Pydantic); esto lo reexporta.
"""

# Todo vive en el dominio, sin Pydantic, para que `doctor` y la ruta rápida
# del hook lo usen sin depender del motor de contexto. Se reexporta aquí para
# que las importaciones de siempre sigan funcionando.
from anchor.domain.scope import (  # noqa: F401
    CODE_PREFIX,
    SYMBOL_SEPARATOR,
    HasScope,
    _literal_prefix,
    _run,
    _tokens,
    applies_to,
    clean as _clean,
    code_patterns,
    escapes as _escapes,
    is_absolute as _is_absolute,
    is_global,
    matches,
    normalize,
    normalize_pattern,
    overlaps,
    pattern_problems,
)

__all__ = [
    "CODE_PREFIX", "SYMBOL_SEPARATOR", "HasScope", "applies_to", "code_patterns", "is_global", "matches",
    "normalize", "normalize_pattern", "overlaps", "pattern_problems",
]
