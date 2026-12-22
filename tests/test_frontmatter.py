"""Pruebas de la separación frontmatter / cuerpo."""

import pytest

from anchor.store.frontmatter import FrontmatterError, split_frontmatter


def test_splits_yaml_and_body() -> None:
    yaml_text, body = split_frontmatter("---\na: 1\nb: 2\n---\n# Título\n\nTexto.\n")

    assert yaml_text == "a: 1\nb: 2"
    assert body == "# Título\n\nTexto.\n"


def test_crlf_is_normalized() -> None:
    yaml_text, body = split_frontmatter("---\r\na: 1\r\n---\r\nTexto\r\n")

    assert yaml_text == "a: 1"
    assert body == "Texto\n"


def test_bom_is_ignored() -> None:
    yaml_text, _ = split_frontmatter("\ufeff---\na: 1\n---\n")

    assert yaml_text == "a: 1"


def test_empty_frontmatter_and_body() -> None:
    assert split_frontmatter("---\n---\n") == ("", "")
    assert split_frontmatter("---\na: 1\n---") == ("a: 1", "")


def test_later_delimiters_belong_to_body() -> None:
    _, body = split_frontmatter("---\na: 1\n---\nantes\n---\ndespués\n")

    assert body == "antes\n---\ndespués\n"


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("a: 1\n---\n", "must start"),
        ("", "must start"),
        (" ---\na: 1\n---\n", "must start"),
        ("----\na: 1\n---\n", "must start"),
        ("---\na: 1\n", "closing"),
        ("---\na: 1\n --- \n", "closing"),
    ],
)
def test_rejects_malformed(text: str, reason: str) -> None:
    with pytest.raises(FrontmatterError, match=reason):
        split_frontmatter(text)
