"""Pruebas del lector YAML restringido."""

import time

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from anchor.store.safe_yaml import MAX_BYTES, MAX_DEPTH, YamlSubsetError, load_mapping

RECORD_EXAMPLE = """\
schema: anchor.record/1
id: dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1
status: active
confidence: 1.0
importance: 5
scope: ["code:.anchor/**", "code:src/anchor/store/**"]
provenance:
  actor: human:owner
  session: ses_01JFX8Q2W3E4R5T6Y7V8J9K0P1
valid_to: null
supersedes: []
links:
  - {type: constrains, target: "code:src/anchor/store"}
"""


# --- Lo que sí se admite --------------------------------------------------


def test_reads_record_example() -> None:
    data = load_mapping(RECORD_EXAMPLE)

    assert data["id"] == "dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1"
    assert data["provenance"] == {
        "actor": "human:owner",
        "session": "ses_01JFX8Q2W3E4R5T6Y7V8J9K0P1",
    }
    assert data["links"] == [{"type": "constrains", "target": "code:src/anchor/store"}]
    assert data["supersedes"] == []


def test_scalars_stay_as_text() -> None:
    data = load_mapping("a: 5\nb: 1.0\nc: true\nd: no\ne: 2026-12-22\nf: 1:30\n")

    assert data == {"a": "5", "b": "1.0", "c": "true", "d": "no", "e": "2026-12-22", "f": "1:30"}


def test_null_only_when_unquoted() -> None:
    data = load_mapping('a: null\nb: ~\nc:\nd: "null"\ne: \'\'\n')

    assert data == {"a": None, "b": None, "c": None, "d": "null", "e": ""}


def test_empty_document_is_empty_mapping() -> None:
    assert load_mapping("") == {}
    assert load_mapping("# solo un comentario\n") == {}


def test_quoted_merge_key_is_a_normal_key() -> None:
    assert load_mapping("'<<': x\n") == {"<<": "x"}


# --- Lo que se rechaza ----------------------------------------------------


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("a: &ancla 1\n", "anchors"),
        ("a: 1\nb: *ancla\n", "aliases"),
        ("a: &x [1]\nb: *x\n", "anchors"),
        ("a: !!python/object:os.system x\n", "tags"),
        ("a: !propia x\n", "tags"),
        ("a: !!str 5\n", "tags"),
        ("base: {x: 1}\n<<: {y: 2}\n", "merge keys"),
        ("a: 1\na: 2\n", "duplicate key"),
        ("? [a, b]\n: 1\n", "keys must be strings"),
        ("a: 1\n---\nb: 2\n", "one document"),
        ("- a\n- b\n", "must be a mapping"),
        ("solo texto\n", "must be a mapping"),
        ("a: [1, 2\n", "invalid YAML"),
    ],
)
def test_rejects_outside_subset(text: str, reason: str) -> None:
    with pytest.raises(YamlSubsetError, match=reason):
        load_mapping(text)


def test_rejects_too_deep() -> None:
    text = "a: " + "[" * (MAX_DEPTH + 1) + "]" * (MAX_DEPTH + 1) + "\n"

    with pytest.raises(YamlSubsetError, match="nesting"):
        load_mapping(text)


def test_rejects_too_big() -> None:
    text = "a: " + "x" * MAX_BYTES + "\n"

    with pytest.raises(YamlSubsetError, match="exceeds"):
        load_mapping(text)


def test_error_message_has_position() -> None:
    with pytest.raises(YamlSubsetError, match=r"line 2, column 1"):
        load_mapping("a: 1\na: 2\n")


def test_sexagesimal_number_is_fast_and_stays_text() -> None:
    """CVE-2026-142207: en `safe_load`, esto tardaba un tiempo cuadrático."""
    value = ":".join(["1"] * 5000)

    start = time.perf_counter()
    data = load_mapping(f"a: {value}\n")
    elapsed = time.perf_counter() - start

    assert data == {"a": value}
    assert elapsed < 1.0


# --- Propiedad: lo que escribe un emisor estándar se lee igual -------------

texts = st.text(st.characters(codec="utf-8", exclude_categories=["Cs"]), max_size=20)
keys = texts.filter(lambda key: key != "<<")
values = st.recursive(
    texts,
    lambda children: st.lists(children, max_size=4) | st.dictionaries(keys, children, max_size=4),
    max_leaves=12,
)


@given(st.dictionaries(keys, values, max_size=6))
def test_roundtrip_with_standard_emitter(data: dict) -> None:
    # Sin allow_unicode, el emisor escapa todo lo que no es ASCII ("\N", "\L"...).
    # Con allow_unicode=True, PyYAML escribe mal los saltos de línea Unicode
    # (U+0085, U+2028, U+2029) y el texto ya no significa lo mismo.
    text = yaml.safe_dump(data)

    assert load_mapping(text) == data


# --- El árbol se arma con una sola pasada, igual que yaml.compose ----------


def _shape(node: yaml.Node | None) -> object:
    """Todo lo que el lector usa de un nodo: clase, valor, estilo y posición."""
    if node is None:
        return None
    marks = (node.start_mark.index, node.end_mark.index)
    if isinstance(node, yaml.ScalarNode):
        return ("scalar", node.value, node.style, marks)
    if isinstance(node, yaml.SequenceNode):
        return ("seq", [_shape(item) for item in node.value], marks)
    return ("map", [(_shape(k), _shape(v)) for k, v in node.value], marks)


@pytest.mark.parametrize(
    "text",
    ["", "# nada\n", "---\n", "a: 1\n", RECORD_EXAMPLE, "- a\n- [b, {c: d}]\n", "solo texto\n",
     "a:\n  b:\n    - x\n    - y: z\n      w: ''\n", "? [a, b]\n: 1\n", "a: |\n  uno\n  dos\n"],
)
def test_single_pass_tree_matches_compose(text: str) -> None:
    from anchor.store.safe_yaml import _check_events, _compose

    assert _shape(_compose(_check_events(text))) == _shape(yaml.compose(text, Loader=yaml.BaseLoader))


@given(st.dictionaries(keys, values, max_size=6), st.booleans())
def test_single_pass_tree_matches_compose_property(data: dict, flow: bool) -> None:
    from anchor.store.safe_yaml import _check_events, _compose

    text = yaml.safe_dump(data, default_flow_style=flow)

    assert _shape(_compose(_check_events(text))) == _shape(yaml.compose(text, Loader=yaml.BaseLoader))