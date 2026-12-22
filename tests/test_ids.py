"""Pruebas de los identificadores de registros."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from anchor.domain.ids import (
    MAX_RANDOMNESS,
    MAX_TIMESTAMP_MS,
    ULID_LENGTH,
    IdKind,
    InvalidIdError,
    RecordId,
    decode_crockford,
    encode_crockford,
    new_ulid,
)

timestamps = st.integers(min_value=0, max_value=MAX_TIMESTAMP_MS)
randomness = st.integers(min_value=0, max_value=MAX_RANDOMNESS)
kinds = st.sampled_from(IdKind)


# --- Casos concretos -------------------------------------------------------


def test_known_ulid_value() -> None:
    assert new_ulid(timestamp_ms=0, randomness=0) == "0" * 26
    assert new_ulid(timestamp_ms=MAX_TIMESTAMP_MS, randomness=MAX_RANDOMNESS) == "7" + "Z" * 25


def test_new_id_has_prefix_and_length() -> None:
    record_id = RecordId.new(IdKind.DECISION)

    text = str(record_id)

    assert text.startswith("dec_")
    assert len(text) == len("dec_") + ULID_LENGTH


@pytest.mark.parametrize(
    "text",
    [
        "dec01JFX8Q2W3E4R5T6Y7V8J9K0P1",  # sin guion bajo
        "xyz_01JFX8Q2W3E4R5T6Y7V8J9K0P1",  # prefijo desconocido
        "dec_01JFX8Q2W3E4R5T6Y7V8J9K0P",  # 25 caracteres
        "dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1X",  # 27 caracteres
        "dec_01JFX8Q2W3E4R5T6Y7U8I9O0P1",  # I, O y U no existen en Crockford
        "dec_01jfx8q2w3e4r5t6y7v8j9k0p1",  # minúsculas: no es la forma canónica
        "dec_81JFX8Q2W3E4R5T6Y7V8J9K0P1",  # primer carácter > 7: más de 128 bits
        "",
    ],
)
def test_parse_rejects_invalid_ids(text: str) -> None:
    with pytest.raises(InvalidIdError):
        RecordId.parse(text)


def test_new_ulid_rejects_out_of_range_values() -> None:
    with pytest.raises(ValueError):
        new_ulid(timestamp_ms=MAX_TIMESTAMP_MS + 1, randomness=0)
    with pytest.raises(ValueError):
        new_ulid(timestamp_ms=0, randomness=-1)


# --- Propiedades (hypothesis genera cientos de casos) -----------------------


@given(st.integers(min_value=0, max_value=32**ULID_LENGTH - 1))
def test_crockford_roundtrip(value: int) -> None:
    assert decode_crockford(encode_crockford(value, ULID_LENGTH)) == value


@given(kinds, timestamps, randomness)
def test_parse_is_inverse_of_str(kind: IdKind, ts: int, rnd: int) -> None:
    record_id = RecordId(ulid=new_ulid(ts, rnd), kind=kind)

    assert RecordId.parse(str(record_id)) == record_id


@given(timestamps, randomness)
def test_timestamp_survives_encoding(ts: int, rnd: int) -> None:
    record_id = RecordId(ulid=new_ulid(ts, rnd), kind=IdKind.TASK)

    assert record_id.timestamp_ms == ts


@given(timestamps, timestamps, randomness, randomness)
def test_text_order_follows_time(ts_a: int, ts_b: int, rnd_a: int, rnd_b: int) -> None:
    ulid_a = new_ulid(ts_a, rnd_a)
    ulid_b = new_ulid(ts_b, rnd_b)

    if ts_a < ts_b:
        assert ulid_a < ulid_b