"""Identificadores de registros: `<prefijo>_<ULID>`.

Un ULID son 128 bits: 48 de marca de tiempo (milisegundos desde 1970) y
80 aleatorios, escritos en base32 de Crockford con 26 caracteres. Al ir el
tiempo delante, ordenar los IDs como texto los ordena por fecha de creación.
"""

import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

# Quién hace algo: `human:<nombre>`, `agent:<herramienta>:<sesión>`,
# `plugin:<nombre>` o `importer:<nombre>`. Aquí (sin Pydantic) para que lo use
# la ruta rápida del hook; `anchor.domain.record` lo reexporta.
ACTOR_PATTERN = (
    r"^(human:[^:\s]+"
    r"|agent:[^:\s]+:\S+"
    r"|plugin:[^:\s]+"
    r"|importer:[^:\s]+)$"
)

CROCKFORD_ALPHABET="0123456789ABCDEFGHJKMNPQRSTVWXYZ"
ULID_LENGTH = 26
TIMESTAMP_BITS = 48
RANDOMNESS_BITS = 80
MAX_TIMESTAMP_MS = (1 << TIMESTAMP_BITS) - 1
MAX_RANDOMNESS = (1 << RANDOMNESS_BITS) - 1

# 26 caracteres * 5 bits = 130 bits, pero un ULID solo tiene 128:
# el primer char no puede pasar de "7" (111 en Binario)
_ULID_PATTERN = re.compile(r"[0-7][0-9A-HJKMNP-TV-Z]{25}")

class IdKind(StrEnum):
    """Tipos de identificador y su prefijo."""

    DECISION = "dec"
    MEMORY = "mem"
    RESEARCH = "res"
    POLICY = "pol"
    TASK = "tsk"
    CHECKPOINT = "chk"
    SESSION = "ses"
    EVENT = "evt"

class InvalidIdError(ValueError):
    """El texto no es un identificador válido de ANCHOR."""

def encode_crockford(value: int, length: int) -> str:
    """ Codifica un entero (int) no negativo en base32 de Crockford, rellenado con ceros. """
    if value < 0:
        raise ValueError("value must be >= 0")
    if value >= 32**length:
        raise ValueError(f"value does not fit on {length} chars")

    chars = []

    for _ in range(length):
        value, remainder = divmod(value, 32)
        chars.append(CROCKFORD_ALPHABET[remainder])
    return "".join(reversed(chars))

def decode_crockford(text: str) -> int:
    """Decodifica base32 de Crockford (solo la forma canónica en mayúsculas)."""
    value = 0

    for char in text:
        digit = CROCKFORD_ALPHABET.find(char)
        if digit == -1:
            raise ValueError(f"Char is not valid: {char!r}")
        value = value * 32 + digit

    return value

def new_ulid(timestamp_ms: int | None = None, randomness: int | None = None) -> str:
    """Genera un ULID. Los parámetros existen para que los tests sean deterministas."""
    if timestamp_ms is None:
        timestamp_ms = time.time_ns() // 1_000_000
    if randomness is None:
        import secrets  # aquí: importarlo cuesta milisegundos y quien solo lee no lo usa

        randomness = secrets.randbits(RANDOMNESS_BITS)

    if not 0 <= timestamp_ms <= MAX_TIMESTAMP_MS:
        raise ValueError("timestamp_ms is out of range (48 bits)")
    if not 0 <= randomness <= MAX_RANDOMNESS:
        raise ValueError("randomness is out of range (80 bits)")

    return encode_crockford((timestamp_ms << RANDOMNESS_BITS) | randomness, ULID_LENGTH)

@dataclass(frozen=True, slots=True, order=True)
class RecordId:
    """Identificador tipado. Se escribe como `dec_01JFX...`."""

    ulid: str
    kind: IdKind

    def __post_init__(self) -> None:
        if not _ULID_PATTERN.fullmatch(self.ulid):
            raise InvalidIdError(f"Not valid ULID: {self.ulid!r}")

    def __str__(self) -> str:
        return f"{self.kind}_{self.ulid}"

    @property
    def timestamp_ms(self) -> int:
        return decode_crockford(self.ulid) >> RANDOMNESS_BITS

    @property
    def created_at(self) -> datetime:
        return datetime.fromtimestamp(self.timestamp_ms / 1000, tz=UTC)

    @classmethod
    def new(cls, kind: IdKind) -> "RecordId":
        return cls(ulid=new_ulid(), kind=kind)

    @classmethod
    def parse(cls, text: str) -> "RecordId":
        prefix, separator, ulid = text.partition("_")

        if not separator:
            raise InvalidIdError(f"prefix is missing: {text!r}")

        try:
            kind = IdKind(prefix)
        except ValueError:
            raise InvalidIdError(f"unknown prefix: {prefix!r}") from None

        return cls(ulid=ulid, kind=kind)
        