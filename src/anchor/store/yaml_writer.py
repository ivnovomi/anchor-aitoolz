"""Escritor determinista del subconjunto YAML de ANCHOR.

Es la pareja de `safe_yaml`: todo lo que escribe este módulo lo lee
`load_mapping` y devuelve exactamente los mismos datos. Para unos datos dados
la salida es siempre la misma, byte a byte, así que dos escrituras del mismo
registro no producen diffs.

Estilo de salida:
- Mapas en bloque, con dos espacios de sangría. Las claves se escriben en el
  orden del diccionario (el llamador decide el orden).
- Listas de escalares en una línea: `[a, b]`. Listas que contienen mapas o
  listas, en bloque con `- `; un mapa de solo escalares dentro de una lista se
  escribe en una línea: `- {type: x, target: y}`.
- Texto sin comillas cuando es seguro; si no, entre comillas dobles con
  escapes. `None` se escribe `null`.
"""

import re

type WritableValue = (
    str | int | float | bool | None | list[WritableValue] | dict[str, WritableValue]
)

INDENT = "  "

# Texto que se puede escribir sin comillas, también dentro de [...] y {...}:
# empieza por letra, dígito, "_", "." o "/"; sigue con letras, dígitos y
# algunos signos; puede tener espacios sueltos entre palabras.
_PLAIN = re.compile(r"[\w./][\w./:+\-@()*]*(?: [\w./:+\-@()*]+)*")
_NULL_WORDS = {"", "~", "null"}

_ESCAPES = {
    "\\": "\\\\",
    '"': '\\"',
    "\n": "\\n",
    "\t": "\\t",
    "\r": "\\r",
    "\0": "\\0",
    "\x85": "\\N",  # salto de línea Unicode (NEL)
    "\u2028": "\\L",  # separador de línea
    "\u2029": "\\P",  # separador de párrafo
}


def dump_mapping(data: dict[str, WritableValue]) -> str:
    """Escribe un mapa como YAML. Un mapa vacío da texto vacío."""
    return "".join(_block_mapping(data, level=0))


# --- Escalares ---------------------------------------------------------------


def _scalar(value: str | int | float | bool | None) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):  # antes que int: True también es un int
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    return _string(value)


def _string(text: str) -> str:
    if _is_plain_safe(text):
        return text
    return '"' + "".join(_escape(char) for char in text) + '"'


def _is_plain_safe(text: str) -> bool:
    return (
        text not in _NULL_WORDS
        and _PLAIN.fullmatch(text) is not None
        and ": " not in text  # "a: b" se leería como otra clave
        and not text.endswith(":")
        and text.isprintable()
    )


def _escape(char: str) -> str:
    if char in _ESCAPES:
        return _ESCAPES[char]
    code = ord(char)
    # Fuera del juego de caracteres imprimibles de YAML, o invisible y confuso.
    if code < 0x20 or 0x7F <= code <= 0x9F or 0xD800 <= code <= 0xDFFF or code in (
        0xFEFF,
        0xFFFE,
        0xFFFF,
    ):
        return f"\\u{code:04X}" if code <= 0xFFFF else f"\\U{code:08X}"
    return char


def _is_scalar(value: WritableValue) -> bool:
    return not isinstance(value, list | dict)


# --- Estructuras -------------------------------------------------------------


def _block_mapping(data: dict[str, WritableValue], level: int) -> list[str]:
    lines = []
    pad = INDENT * level
    for key, value in data.items():
        prefix = f"{pad}{_string(key)}:"
        if isinstance(value, dict) and value:
            lines.append(prefix + "\n")
            lines.extend(_block_mapping(value, level + 1))
        elif isinstance(value, list) and value and not all(map(_is_scalar, value)):
            lines.append(prefix + "\n")
            lines.extend(_block_sequence(value, level + 1))
        else:
            lines.append(f"{prefix} {_inline(value)}\n")
    return lines


def _block_sequence(items: list[WritableValue], level: int) -> list[str]:
    lines = []
    pad = INDENT * level
    for item in items:
        if isinstance(item, dict) and item and not all(map(_is_scalar, item.values())):
            nested = _block_mapping(item, level + 1)
            # La primera clave va en la línea del guion: "- clave: valor".
            lines.append(f"{pad}- {nested[0].lstrip()}")
            lines.extend(nested[1:])
        elif isinstance(item, list) and item and not all(map(_is_scalar, item)):
            lines.append(f"{pad}-\n")
            lines.extend(_block_sequence(item, level + 1))
        else:
            lines.append(f"{pad}- {_inline(item)}\n")
    return lines


def _inline(value: WritableValue) -> str:
    """Valor en una sola línea: escalar, `[...]` o `{...}` (solo con escalares dentro)."""
    if isinstance(value, list):
        return "[" + ", ".join(_inline(item) for item in value) + "]"
    if isinstance(value, dict):
        pairs = ", ".join(f"{_string(k)}: {_inline(v)}" for k, v in value.items())
        return "{" + pairs + "}"
    return _scalar(value)
