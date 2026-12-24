"""Construcción de un paquete de contexto (FR-401, FR-402, §7.6).

Dado lo que el agente va a tocar (archivos, una tarea o un texto), reúne por
orden de prioridad:

1. restricciones vigentes que se aplican (siempre);
2. decisiones vigentes que se aplican (siempre);
3. la tarea, si la hay;
4. propuestas pendientes que tocan esos archivos (avisos: aún no obligan);
5. registros relacionados por búsqueda de texto, hasta llenar el presupuesto.

"Se aplica" quiere decir que el ámbito del registro cubre alguno de los
archivos, o que el registro no tiene ámbito (vale para todo el proyecto).

Regla de FR-402: lo obligatorio (1 y 2) nunca se quita en silencio. Si no
cabe entero, se queda solo el título, empezando por lo menos importante, y
se avisa. Lo demás entra mientras quepa y, si no, queda en `excluded` con
el motivo.

Los tokens son una estimación (caracteres / 4): no hay tokenizador, y el
paquete lo dice.
"""

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import JsonValue

from anchor.context.scope import applies_to, code_patterns, is_global, normalize
from anchor.domain.ids import InvalidIdError, RecordId
from anchor.domain.record import Record, Status
from anchor.store.record_store import RecordStore

DEFAULT_BUDGET = 4000
MIN_BUDGET = 200
MAX_BUDGET = 50_000
_RELATED_LIMIT = 8

SECTIONS = ("constraints", "decisions", "task", "pending", "related")
TITLES = {
    "constraints": "Constraints in force",
    "decisions": "Decisions in force",
    "task": "Task",
    "pending": "Pending proposals that touch these files (not binding yet)",
    "related": "Related",
}


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / 4)


@dataclass
class Item:
    record: Record
    path: str  # archivo del registro, relativo a la raíz
    why: str  # por qué entra: "applies to src/x/**", "whole project", "search"…
    full: bool = True  # False: solo el título (no cabía entero)

    @property
    def text(self) -> str:
        return self.record.body.strip() if self.full else ""

    def cost(self) -> int:
        return estimate_tokens(f"{self.record.id} {self.record.title} {self.why} {self.path}\n{self.text}") + 4


@dataclass
class ContextPackage:
    files: list[str]
    task: Record | None
    query: str | None
    budget: int
    sections: dict[str, list[Item]] = field(default_factory=lambda: {name: [] for name in SECTIONS})
    excluded: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def estimated_tokens(self) -> int:
        return sum(item.cost() for items in self.sections.values() for item in items)

    def included_ids(self) -> list[str]:
        return [str(item.record.id) for items in self.sections.values() for item in items]

    def to_json(self) -> dict[str, JsonValue]:
        return {
            "schema": "anchor.context/1",
            "files": list(self.files),
            "task": str(self.task.id) if self.task else None,
            "query": self.query,
            "budget": self.budget,
            "estimated_tokens": self.estimated_tokens,
            "tokens_are_estimated": True,
            "sections": [
                {
                    "kind": name,
                    "items": [
                        {
                            "id": str(item.record.id),
                            "type": item.record.type,
                            "status": str(item.record.status),
                            "title": item.record.title,
                            "importance": item.record.importance,
                            "why": item.why,
                            "summarized": not item.full,
                            "text": item.text,
                            "cite": {"record": str(item.record.id), "path": item.path},
                        }
                        | ({"state": str(item.record.task_state)} if item.record.task_state else {})
                        for item in items
                    ],
                }
                for name, items in self.sections.items()
                if items
            ],
            "excluded": [{"id": record_id, "reason": reason} for record_id, reason in self.excluded],
            "warnings": list(self.warnings),
        }


def delivery_data(package: ContextPackage) -> dict[str, JsonValue]:
    """Datos del evento `context.delivered` (FR-404): qué entró y qué no."""
    return {
        "files": list(package.files),
        "task": str(package.task.id) if package.task else None,
        "query": package.query,
        "budget": package.budget,
        "estimated_tokens": package.estimated_tokens,
        "included": package.included_ids(),
        "excluded": [record_id for record_id, _ in package.excluded],
    }


class ContextError(ValueError):
    """La petición no se puede atender (tarea inexistente, sin nada que buscar…)."""


def build(
    root: Path,
    *,
    files: list[str] | None = None,
    task: str | None = None,
    budget: int = DEFAULT_BUDGET,
    related: bool = True,
) -> ContextPackage:
    """El paquete para tocar `files` y/o hacer `task` (un ID de tarea o un texto).

    Con `related=False` no se busca por texto (sección 5): el hook previo a
    editar solo quiere lo que el ámbito de los registros dice, y rápido."""
    budget = max(MIN_BUDGET, min(MAX_BUDGET, budget))
    paths = [normalize(path, root) for path in files or []]
    store = RecordStore(root)
    records = [item.record for item in store.load_all() if item.record is not None]
    # Lo mismo que `store.path_for(r).relative_to(root)` para cada registro,
    # pero sin crear y comparar un `Path` por registro (con cientos, se nota).
    base = store.base.relative_to(root).as_posix()
    location = {str(r.id): f"{base}/{r.type.split('.', 1)[0]}/{r.id}.md" for r in records}

    task_record, query = _resolve_task(task, records)
    if not paths and task_record is None and not query:
        raise ContextError("say what the context is for: some files, a task ID or a short description")

    package = ContextPackage(files=paths, task=task_record, query=query, budget=budget)
    task_patterns = code_patterns(task_record) if task_record else []

    def why(record: Record) -> str | None:
        hits = applies_to(record, paths, task_patterns)
        if hits:
            return "applies to " + ", ".join(hits)
        return "whole project" if is_global(record) else None

    def item(record: Record, reason: str) -> Item:
        return Item(record, location[str(record.id)], reason)

    def ranked(predicate) -> list[Item]:  # type: ignore[no-untyped-def]
        chosen = [(r, why(r)) for r in records if predicate(r)]
        # Primero lo que cubre los archivos, después lo global; dentro, por importancia.
        chosen = [(r, w) for r, w in chosen if w is not None]
        chosen.sort(key=lambda rw: (rw[1] == "whole project", -rw[0].importance, str(rw[0].id)))
        return [item(r, w) for r, w in chosen]

    # 1 y 2: obligatorio.
    mandatory = {
        "constraints": ranked(lambda r: r.type.startswith("policy.") and r.status is Status.ACTIVE),
        "decisions": ranked(lambda r: r.type == "memory.decision" and r.status is Status.ACTIVE),
    }
    _fit_mandatory(package, mandatory)
    remaining = budget - package.estimated_tokens

    def offer(section: str, candidate: Item) -> None:
        nonlocal remaining
        if candidate.cost() <= remaining:
            package.sections[section].append(candidate)
            remaining -= candidate.cost()
            return
        candidate.full = False
        if candidate.record.body.strip() and candidate.cost() <= remaining:
            package.sections[section].append(candidate)
            remaining -= candidate.cost()
            return
        package.excluded.append((str(candidate.record.id), "budget"))

    # 3: la tarea.
    if task_record is not None:
        offer("task", item(task_record, "the task"))

    # 4: propuestas que tocan estos archivos (las globales no: serían ruido).
    taken = set(package.included_ids())
    for record in sorted(records, key=lambda r: (-r.importance, str(r.id))):
        if record.status is not Status.PROPOSED or str(record.id) in taken or is_global(record):
            continue
        hits = applies_to(record, paths, task_patterns)
        if hits:
            candidate = item(record, "applies to " + ", ".join(hits))
            candidate.full = False  # una propuesta no obliga: basta con saber que existe
            offer("pending", candidate)

    # 5: relacionados por texto.
    search_text = " ".join(part for part in (query, task_record.title if task_record else None, *_file_words(paths)) if part)
    if related and search_text:
        taken = set(package.included_ids()) | {record_id for record_id, _ in package.excluded}
        from anchor.index.sqlite_index import RecordIndex  # sqlite3 solo hace falta aquí

        by_id = {str(r.id): r for r in records}
        index = RecordIndex(root)
        index.sync()
        result = index.search(search_text, statuses=(str(Status.ACTIVE),), limit=_RELATED_LIMIT + len(taken))
        for hit in result.hits:
            record = by_id.get(hit.id)
            if record is None or hit.id in taken or record.type.startswith("checkpoint."):
                continue
            if len(package.sections["related"]) >= _RELATED_LIMIT:
                break
            offer("related", item(record, "search"))

    return package


def _resolve_task(task: str | None, records: list[Record]) -> tuple[Record | None, str | None]:
    if not task or not task.strip():
        return None, None
    text = task.strip()
    if re.fullmatch(r"[a-z]{3}_[0-9A-Za-z]{26}", text):
        try:
            record_id = RecordId.parse(text)
        except InvalidIdError as error:
            raise ContextError(str(error)) from None
        for record in records:
            if record.id == record_id:
                if record.task_state is None:
                    raise ContextError(f"{text} is a {record.type}, not a task")
                return record, None
        raise ContextError(f"no task with id {text}")
    return None, text


def _fit_mandatory(package: ContextPackage, mandatory: dict[str, list[Item]]) -> None:
    """Lo obligatorio entra siempre. Si no cabe entero, los menos importantes
    se quedan en título (los globales antes que los que cubren los archivos)."""
    for name, items in mandatory.items():
        package.sections[name] = items
    everything = [item for items in mandatory.values() for item in items]
    order = sorted(everything, key=lambda i: (i.why != "whole project", i.record.importance))
    summarized = 0
    for candidate in order:
        if package.estimated_tokens <= package.budget:
            break
        if candidate.full and candidate.record.body.strip():
            candidate.full = False
            summarized += 1
    if summarized:
        package.warnings.append(
            f"{summarized} constraints/decisions shown by title only to fit the budget; "
            "read them with anchor_show (or `anchor show <id>`) before acting against them"
        )
    if package.estimated_tokens > package.budget:
        package.warnings.append(
            f"the constraints and decisions in force alone exceed the budget ({package.estimated_tokens} "
            f"> {package.budget} estimated tokens); they are all included anyway"
        )


def _file_words(paths: list[str]) -> list[str]:
    """Palabras útiles de las rutas: `src/anchor/store/safe_yaml.py` → `store safe yaml`."""
    words: list[str] = []
    for path in paths:
        parts = Path(path).with_suffix("").parts[-2:]
        words += [w for part in parts for w in re.split(r"[\W_]+", part) if len(w) > 2]
    return words


# --- texto -------------------------------------------------------------------


def render(package: ContextPackage) -> str:
    head = ["ANCHOR context"]
    if package.files:
        head.append("files: " + ", ".join(package.files))
    if package.task:
        head.append(f"task: {package.task.id}")
    elif package.query:
        head.append(f'for: "{package.query}"')
    out = [" · ".join(head), f"~{package.estimated_tokens} of {package.budget} tokens (estimated)"]

    for name in SECTIONS:
        items = package.sections[name]
        if not items:
            continue
        out += ["", f"{TITLES[name]} ({len(items)})"]
        for item in items:
            r = item.record
            state = f" [{r.task_state}]" if r.task_state else ""
            out.append(f"- {r.id}  {r.title}{state}  ({item.why}; {item.path})")
            if item.text:
                out += [f"    {line}" if line else "" for line in item.text.splitlines()]
            elif item.record.body.strip():
                out.append("    (title only: read it with anchor_show)")
    if not package.sections["constraints"] and not package.sections["decisions"]:
        out += ["", "No constraint or decision in force applies to this."]
    if package.excluded:
        out += ["", f"Left out ({len(package.excluded)}): " + ", ".join(f"{i} ({why})" for i, why in package.excluded)]
    for warning in package.warnings:
        out.append(f"! {warning}")
    out += ["", "Decisions in force are binding: ask the user before going against one."]
    return "\n".join(out) + "\n"
