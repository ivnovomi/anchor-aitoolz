"""Pruebas del escritor YAML determinista."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from anchor.store.safe_yaml import load_mapping
from anchor.store.yaml_writer import dump_mapping

# --- Salida exacta -----------------------------------------------------------


def test_output_style() -> None:
    data = {
        "id": "dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1",
        "title": "Texto plano como fuente de verdad",
        "scope": ["code:.anchor/**", "code:src/anchor/store/**"],
        "provenance": {"actor": "human:owner", "session": None},
        "links": [{"type": "constrains", "target": "code:src/anchor/store"}],
        "supersedes": [],
        "extra": {},
    }

    assert dump_mapping(data) == (
        "id: dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1\n"
        "title: Texto plano como fuente de verdad\n"
        "scope: [code:.anchor/**, code:src/anchor/store/**]\n"
        "provenance:\n"
        "  actor: human:owner\n"
        "  session: null\n"
        "links:\n"
        "  - {type: constrains, target: code:src/anchor/store}\n"
        "supersedes: []\n"
        "extra: {}\n"
    )


@pytest.mark.parametrize(
    ("value", "written"),
    [
        ("plain text", "plain text"),
        ("", '""'),  # sin comillas sería None
        ("null", '"null"'),
        ("~", '"~"'),
        ("a, b", '"a, b"'),  # la coma rompería [...]
        ("a: b", '"a: b"'),  # parecería otra clave
        ("- item", '"- item"'),  # parecería una lista
        ("#tag", '"#tag"'),  # parecería un comentario
        ("&x", '"&x"'),  # parecería un ancla
        (" lead", '" lead"'),  # los espacios de los extremos se perderían
        ("trail ", '"trail "'),
        ("ends:", '"ends:"'),
        ('say "hi"', '"say \\"hi\\""'),
        ("line1\nline2", '"line1\\nline2"'),
        ("\x85\u2028\u2029", '"\\N\\L\\P"'),  # saltos de línea Unicode, siempre escapados
        ("\ufeff", '"\\uFEFF"'),
        ("año", "año"),
    ],
)
def test_string_quoting(value: str, written: str) -> None:
    assert dump_mapping({"k": value}) == f"k: {written}\n"


def test_numbers_and_booleans() -> None:
    assert dump_mapping({"a": 1, "b": 1.0, "c": True, "d": False}) == (
        "a: 1\nb: 1.0\nc: true\nd: false\n"
    )


def test_nested_structures() -> None:
    data = {"a": [{"k": [1, 2]}, ["z"], [{"x": "y"}]], "b": {"c": {"d": "e"}}}

    assert dump_mapping(data) == (
        "a:\n"
        "  - k: [1, 2]\n"
        "  - [z]\n"
        "  -\n"
        "    - {x: y}\n"
        "b:\n"
        "  c:\n"
        "    d: e\n"
    )


def test_empty_mapping_is_empty_text() -> None:
    assert dump_mapping({}) == ""


# --- Propiedades -------------------------------------------------------------

# Dos tipos de texto: cualquiera que se pueda guardar en UTF-8 (sin
# "surrogates" sueltos) y texto hecho solo de caracteres con significado
# especial en YAML, que es donde están los fallos.
any_text = st.text(st.characters(codec="utf-8", exclude_categories=["Cs"]), max_size=20)
yaml_symbols = st.text(st.sampled_from(list("ab :,-#&*!|>'\"%@`[]{}?~\n\t\\ .0/")), max_size=8)
texts = any_text | yaml_symbols
values = st.recursive(
    st.none() | texts,
    lambda children: st.lists(children, max_size=4) | st.dictionaries(texts, children, max_size=4),
    max_leaves=15,
)
mappings = st.dictionaries(texts.filter(lambda k: k != "<<"), values, max_size=6)


@given(mappings)
def test_reader_gets_back_exactly_what_was_written(data: dict) -> None:
    assert load_mapping(dump_mapping(data)) == data


@given(mappings)
def test_writing_is_stable(data: dict) -> None:
    once = dump_mapping(data)

    assert dump_mapping(load_mapping(once)) == once
