"""Lectura y escritura de registros: texto del archivo ↔ `Record` validado."""

from pydantic import ValidationError

from anchor.domain.record import Record
from anchor.store.frontmatter import FrontmatterError, split_frontmatter
from anchor.store.safe_yaml import YamlSubsetError, load_mapping
from anchor.store.yaml_writer import dump_mapping


class RecordFormatError(ValueError):
    """El archivo no es un registro válido.

    `problems` tiene un texto por problema; el mensaje los lista todos.
    """

    def __init__(self, problems: list[str]) -> None:
        self.problems = list(problems)
        super().__init__("invalid record:\n" + "\n".join(f"  - {p}" for p in self.problems))


def parse_record(text: str) -> Record:
    """Lee el texto completo de un archivo de registro y lo valida."""
    try:
        yaml_text, body = split_frontmatter(text)
        data = load_mapping(yaml_text)
    except (FrontmatterError, YamlSubsetError) as error:
        raise RecordFormatError([str(error)]) from None

    if "body" in data:
        raise RecordFormatError(["'body' is reserved for the Markdown content"])

    try:
        return Record.model_validate({**data, "body": body})
    except ValidationError as error:
        raise RecordFormatError(describe_validation_error(error)) from None


def describe_validation_error(error: ValidationError) -> list[str]:
    """Un texto por problema: `campo.subcampo: mensaje`."""
    problems = []
    for problem in error.errors(include_url=False):
        location = ".".join(str(part) for part in problem["loc"]) or "record"
        problems.append(f"{location}: {problem['msg']}")
    return problems


def dump_record(record: Record) -> str:
    """Texto canónico del archivo de un registro.

    Se escriben todos los campos, en el orden del modelo, para que dos
    escrituras del mismo registro sean idénticas byte a byte. El cuerpo va
    tal cual tras el frontmatter.

    Excepción: `state` solo se escribe si existe (solo lo tienen las tareas),
    para que los registros anteriores a FR-601 no cambien ni un byte.
    """
    exclude = {"body"} if record.state is not None else {"body", "state"}
    data = record.model_dump(mode="json", by_alias=True, exclude=exclude)
    return f"---\n{dump_mapping(data)}---\n{record.body}"
