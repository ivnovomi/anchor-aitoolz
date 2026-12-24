"""Servidor MCP de ANCHOR por stdio (FR-902).

Herramientas acotadas, para que el agente trabaje con la memoria del proyecto
sin pasar por la shell:

- `anchor_recover`, `anchor_query`, `anchor_show` y `anchor_context` solo leen
  registros (`anchor_context` anota en el log qué entregó, FR-404).
- `anchor_propose`, `anchor_task` y `anchor_checkpoint` escriben, pero nunca
  deciden: lo propuesto nace `proposed` y solo una persona lo acepta; una
  tarea llega como mucho a `done_claimed` y solo una persona la cierra.

**No hay `accept` ni `reject` por MCP, a propósito.** Aceptar es cosa del
humano, con `/anchor:review` o el CLI.

Solo este módulo importa el SDK `mcp` (decisión dec_01MAFJBWHNB9EAXK5GQD06TMFT):
el CLI y `anchor hook` no lo cargan, así que no pagan su tiempo de arranque.
Transporte: solo stdio, sin red.
"""

import functools
import os
import re
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from anchor.context.engine import ContextError, build, delivery_data, render
from anchor.domain.event import EventKind
from anchor.domain.ids import InvalidIdError, RecordId
from anchor.domain.lifecycle import TransitionError
from anchor.domain.record import ACTOR_PATTERN, TaskState
from anchor.index.sqlite_index import INDEX_BUSY_MESSAGE, LIVE_STATUSES, RecordIndex, is_busy_error
from anchor.interfaces.presenters import render_record
from anchor.recovery.report import checkpoint_content, gather, render_recover
from anchor.services.records import EventNotLoggedError, RecordNotFoundError, RecordService, Session
from anchor.store.project import find_project_root
from anchor.store.record_store import MemoryCache, RecordStore, memory_cache, read_record_text
from anchor.store.records import RecordFormatError, parse_record

INSTRUCTIONS = """\
ANCHOR is this project's memory: decisions, constraints and tasks stored as text in .anchor/.
- Decisions in force are binding. Before changing files, call anchor_context with them to get the decisions and constraints that apply.
- Before deciding something architectural, search with anchor_query.
- Record new decisions and tasks with anchor_propose. They start as proposed; only the user can accept them.
- At the end of a work session, save the state with anchor_checkpoint.
"""

_NOT_ENABLED = (
    "This project does not use ANCHOR yet (no .anchor/ folder). Do not create one on your own: "
    "if the user wants project memory, suggest the /anchor:start command."
)
# Sin `close`: confirmar que una tarea está hecha es del humano.
_TASK_MOVES = {"start": TaskState.IN_PROGRESS, "block": TaskState.BLOCKED,
               "done": TaskState.DONE_CLAIMED, "reopen": TaskState.IN_PROGRESS}

_READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
_WRITES = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)


class _Project:
    """Proyecto y sesión de ANCHOR, resueltos al usarse (no al arrancar)."""

    def __init__(self, start: Path, actor: str) -> None:
        self.start = start
        self.actor = actor
        self._session: Session | None = None

    def root(self) -> Path:
        root = find_project_root(self.start)
        if root is None:
            raise ToolError(_NOT_ENABLED)
        return root

    def service(self) -> RecordService:
        # Una sesión de ANCHOR por proceso: el servidor vive lo que la sesión del agente.
        if self._session is None:
            self._session = Session.start(self.actor, os.environ.get("ANCHOR_SESSION") or None)
        return RecordService(self.root(), self._session)


def _tool[**P, R](function: Callable[P, R], memo: dict[str, MemoryCache]) -> Callable[P, R]:
    """Envuelve una herramienta:

    - los registros leídos se guardan en `memo` (en memoria, mientras viva el
      servidor) y en la siguiente llamada basta un `stat` por archivo para
      saber si siguen igual;
    - todo error llega al agente como ToolError con su motivo: el SDK oculta
      el mensaje de cualquier otra excepción ("Error executing tool ...") y
      el agente no sabría qué pasa ni qué hacer.
    """

    @functools.wraps(function)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            with memory_cache(memo):
                return function(*args, **kwargs)
        except ToolError:
            raise
        except Exception as error:
            if is_busy_error(error):
                raise ToolError(INDEX_BUSY_MESSAGE) from None
            if isinstance(error, EventNotLoggedError):
                raise ToolError(str(error)) from None
            if isinstance(error, OSError):
                where = f"{error.filename}: " if error.filename else ""
                raise ToolError(f"{where}{error.strerror or error}") from None
            raise ToolError(f"{type(error).__name__}: {error}") from None

    return wrapper


DEFAULT_ACTOR = "agent:claude-code:unknown"


def build_server(start: Path, actor: str) -> MCPServer:
    # Quien habla con este servidor es siempre un agente: nunca puede actuar
    # como `human:` (aceptar, cerrar tareas) aunque ANCHOR_ACTOR lo diga. Se
    # usa el actor por defecto con un aviso, en vez de no arrancar: sin
    # servidor el agente se quedaría también sin `anchor_context`, y lo que
    # importa (no hacerse pasar por humano) se cumple igual.
    if not actor.startswith("agent:") or not re.fullmatch(ACTOR_PATTERN, actor):
        print(
            f"anchor mcp: ANCHOR_ACTOR={actor!r} is not an agent actor (agent:<tool>:<model>); "
            f"using {DEFAULT_ACTOR}",
            file=sys.stderr,
        )
        actor = DEFAULT_ACTOR
    project = _Project(start, actor)
    server = MCPServer("anchor", instructions=INSTRUCTIONS)
    memo: dict[str, MemoryCache] = {}

    def tool[**P, R](annotations: ToolAnnotations) -> Callable[[Callable[P, R]], Callable[P, R]]:
        def register(function: Callable[P, R]) -> Callable[P, R]:
            return server.tool(annotations=annotations)(_tool(function, memo))

        return register

    @tool(_READ_ONLY)
    def anchor_recover(max_chars: int = 6000) -> str:
        """The project's current state: Git, the last checkpoint and what changed since, decisions
        and constraints in force, open tasks and proposals waiting for review. `max_chars` is the
        size limit of the report: greater than 0, at most 10000 (larger values are lowered)."""
        # Como el CLI: un límite de cero o negativo es un error, no "sin límite".
        if max_chars <= 0:
            raise ToolError(f"max_chars must be greater than 0, not {max_chars}")
        return render_recover(gather(project.root()), datetime.now(UTC), max_chars=min(max_chars, 10_000))

    @tool(_READ_ONLY)
    def anchor_context(files: list[str] | None = None, task: str | None = None, budget: int = 4000) -> str:
        """What you must know before changing some files or doing a task: the constraints and
        decisions in force that apply to them (always included), the task, pending proposals that
        touch those files, and related records, with citations. Call it before editing files.
        `files` are paths relative to the project; `task` is a task ID or a short description;
        `budget` is a size limit in estimated tokens."""
        service = project.service()
        try:
            package = build(service.store.root, files=files or [], task=task, budget=budget)
        except ContextError as error:
            raise ToolError(str(error)) from None
        try:
            service.log_event(EventKind.CONTEXT_DELIVERED, delivery_data(package))
        except OSError as error:  # anotar la entrega no puede impedir leer
            print(f"anchor mcp: warning: could not log the delivery: {error}", file=sys.stderr)
        return render(package)

    @tool(_READ_ONLY)
    def anchor_query(question: str, limit: int = 8, include_archived: bool = False) -> str:
        """Full-text search over the project's records. Natural-language questions work.
        Returns one line per record: ID, status and title, with the matching text."""
        index = RecordIndex(project.root())
        index.sync()
        statuses = None if include_archived else tuple(LIVE_STATUSES)
        result = index.search(question, statuses=statuses, limit=max(1, min(limit, 25)))
        if not result.hits:
            return "No matches."
        lines = [] if result.all_words else ["No record has all the words; these have some of them."]
        for hit in result.hits:
            lines.append(f"{hit.id}  {hit.status}  {hit.title}")
            if "[" in hit.snippet:
                lines.append(f"    {' '.join(hit.snippet.split())}")
        return "\n".join(lines)

    @tool(_READ_ONLY)
    def anchor_show(record_id: str) -> str:
        """One record in full, by its ID (for example dec_01...)."""
        try:
            # El id se valida antes de mirar el disco (`find` lo hace primero).
            requested = RecordId.parse(record_id.strip())
            path = RecordStore(project.root()).find(requested)
            record = parse_record(read_record_text(path))
        except (InvalidIdError, RecordNotFoundError):
            raise ToolError(f"no record with id {record_id}") from None
        except RecordFormatError as error:
            raise ToolError(f"record {record_id} is not valid: {error}") from None
        if record.id != requested:
            raise ToolError(f"{path.name} contains {record.id}, not {requested}; run `anchor doctor`")
        return render_record(record)

    @tool(_WRITES)
    def anchor_propose(
        record_type: str,
        title: str,
        body: str = "",
        importance: int = 3,
        source: str | None = None,
        category: str | None = None,
        scope: list[str] | None = None,
    ) -> str:
        """Propose a record for the user to review: a decision (memory.decision), a constraint
        (policy.constraint), a task (task.item) or a note (memory.note). It starts as proposed and
        has no effect until the user accepts it. `source` says where it comes from (file, commit, URL).
        `scope` limits it to some files, e.g. ["code:src/store/**"] (paths relative to the project,
        with '/'); without it, it applies to the whole project."""
        try:
            record = project.service().propose(
                record_type=record_type, title=title, body=body, importance=importance, source=source,
                category=category, scope=scope,
            )
        except ValueError as error:  # validación del registro (tipo, importancia…)
            raise ToolError(f"invalid proposal: {error}") from None
        return f"proposed {record.id}: {record.title}\nThe user can review it with /anchor:review."

    @tool(_WRITES)
    def anchor_task(record_id: str, action: str, note: str | None = None) -> str:
        """Update a task's progress: `start`, `block`, `done` or `reopen`. Use `done` when you have
        finished a task: it is recorded as done but unverified, and the user confirms and closes it
        (you cannot close it). `note` says why, for example what was done or what blocks it."""
        state = _TASK_MOVES.get(action.strip().lower())
        if state is None:
            raise ToolError(f"unknown action {action!r}: use start, block, done or reopen")
        try:
            record = project.service().move_task(RecordId.parse(record_id.strip()), state, reason=note)
        except (InvalidIdError, RecordNotFoundError, TransitionError) as error:
            raise ToolError(str(error)) from None
        follow_up = "\nThe user can confirm and close it with /anchor:review." if state is TaskState.DONE_CLAIMED else ""
        return f"{record.id} is now {record.task_state}: {record.title}{follow_up}"

    @tool(_WRITES)
    def anchor_checkpoint(summary: str) -> str:
        """Save a checkpoint at the end of a work session. ANCHOR derives the state from Git and
        its event log; `summary` (what was done, what is unfinished, the next step) is stored as an
        unverified agent summary."""
        service = project.service()
        title, body, data = checkpoint_content(gather(service.store.root), summary)
        record = service.record_checkpoint(title=title, body=body, data=data)
        return f"checkpoint {record.id}: {title}"

    return server


def run(project: Path | None = None) -> int:
    start = project or Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd())
    actor = os.environ.get("ANCHOR_ACTOR") or DEFAULT_ACTOR
    build_server(start, actor).run("stdio")
    return 0
