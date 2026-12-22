"""Separación del frontmatter YAML y el cuerpo Markdown.

Formato:

    ---
    clave: valor
    ---
    Cuerpo en Markdown...

La primera línea tiene que ser exactamente `---`, y el frontmatter termina en la
siguiente línea que sea exactamente `---`. Lo que venga después es el cuerpo,
aunque contenga más líneas `---`.
"""

DELIMITER = "---"


class FrontmatterError(ValueError):
    """El texto no empieza por un bloque de frontmatter bien cerrado."""


def split_frontmatter(text: str) -> tuple[str, str]:
    """Devuelve `(yaml, cuerpo)`. Normaliza saltos de línea CRLF a LF."""
    text = text.removeprefix("\ufeff").replace("\r\n", "\n")
    lines = text.split("\n")

    if lines[0] != DELIMITER:
        raise FrontmatterError("text must start with a '---' line")

    for index, line in enumerate(lines[1:], start=1):
        if line == DELIMITER:
            yaml_text = "\n".join(lines[1:index])
            body = "\n".join(lines[index + 1 :])
            return yaml_text, body

    raise FrontmatterError("closing '---' line not found")
