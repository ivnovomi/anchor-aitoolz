"""Lector de un subconjunto restringido de YAML (§7.3 de la especificación).

Solo admite mapas, listas y escalares. Todo escalar se devuelve como texto,
salvo `null`, `~` o un valor vacío sin comillas, que se devuelven como `None`.
Convertir "5" en int o "2026-12-22" en fecha es trabajo del esquema (Pydantic),
no del lector.

Se rechaza todo lo demás: anclas y alias, etiquetas, claves de fusión `<<`,
claves duplicadas, claves que no son texto, varios documentos, anidamiento
excesivo y textos demasiado grandes. El texto puede venir de terceros (skills),
así que se trata como entrada no confiable.
"""

import yaml
from yaml.events import (
    AliasEvent,
    CollectionStartEvent,
    DocumentStartEvent,
    MappingEndEvent,
    NodeEvent,
    SequenceEndEvent
)
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

MAX_BYTES = 64 * 1024
MAX_DEPTH = 16
_NULL_WORDS = {"", "~", "null"}

type YamlValue = str | None | list[YamlValue] | dict[str,YamlValue]

class YamlSubsetError(ValueError):
    """El texto no es YAML válido o usa algo fuera del subconjunto permitido."""

def load_mapping(text: str) -> dict[str, YamlValue]:
    """Lee `text` y devuelve un diccionario. Un documento vacío devuelve `{}`."""
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise YamlSubsetError(f"text exceeds {MAX_BYTES} bytes")

    try:
        _check_events(text)
        root = yaml.compose(text, Loader=yaml.BaseLoader)
    except yaml.YAMLError as error:
        raise YamlSubsetError(f"invalid YAML: {error}") from None

    if root is None:
        return {}
    if not isinstance(root, MappingNode):
        raise YamlSubsetError(f"document must be a mapping {_where(root)}")

    return _mapping_to_dict(root)

def _check_events(text: str) -> None:
    """Primera pasada: recorre los eventos del parser sin construir nada."""
    documents = 0
    depth = 0

    for event in yaml.parse(text, Loader=yaml.BaseLoader):
        if isinstance(event, DocumentStartEvent):
            documents += 1
            if documents > 1:
                raise YamlSubsetError(f"only one document is allowed {_where(event)}")
        if isinstance(event, AliasEvent):
            raise YamlSubsetError(f"aliases are not allowed {_where(event)}")
        if isinstance(event, NodeEvent) and event.anchor is not None:
            raise YamlSubsetError(f"anchors are not allowed {_where(event)}")
        if isinstance(event, NodeEvent) and getattr(event, "tag", None) is not None:
            raise YamlSubsetError(f"tags are not allowed {_where(event)}")
        if isinstance(event, CollectionStartEvent):
            depth += 1
            if depth > MAX_DEPTH:
                raise YamlSubsetError(f"nesting deeper than {MAX_DEPTH} {_where(event)}")
        if isinstance(event, (MappingEndEvent, SequenceEndEvent)):
            depth -= 1

def _to_value(node: Node) -> YamlValue:
    if isinstance(node, ScalarNode):
        if node.style is None and node.value in _NULL_WORDS:
            return None
        return node.value
    if isinstance(node, SequenceNode):
        return [_to_value(item) for item in node.value]
    if isinstance(node, MappingNode):
        return _mapping_to_dict(node)
    raise YamlSubsetError(f"unsupported node {_where(node)}")


def _mapping_to_dict(node: MappingNode) -> dict[str, YamlValue]:
    result: dict[str, YamlValue] = {}

    for key_node, value_node in node.value:
        if not isinstance(key_node, ScalarNode):
            raise YamlSubsetError(f"keys must be strings {_where(key_node)}")
        key = key_node.value
        if key == "<<" and key_node.style is None:
            raise YamlSubsetError(f"merge keys '<<' are not allowed {_where(key_node)}")
        if key in result:
            raise YamlSubsetError(f"duplicate key {key!r} {_where(key_node)}")
        result[key] = _to_value(value_node)

    return result


def _where(item: Node | yaml.Event) -> str:
    """Posición legible para los mensajes: línea y columna empiezan en 1."""
    mark = item.start_mark
    return f"(line {mark.line + 1}, column {mark.column + 1})"

