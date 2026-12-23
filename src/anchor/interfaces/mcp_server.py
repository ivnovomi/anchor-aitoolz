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

import os
import re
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
from anchor.index.sqlite_index import RecordIndex
from anchor.recovery.report import checkpoint_content, gather, render_recover
from anchor.services.records import RecordNotFoundError, RecordService, Session
from anchor.store.project import find_project_root
from anchor.store.record_store import RecordStore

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


def build_server(start: Path, actor: str) -> MCPServer:
    if not re.match(ACTOR_PATTERN, actor):
        raise ValueError(f"invalid actor: {actor!r}")
    project = _Project(start, actor)
    server = MCPServer("anchor", instructions=INSTRUCTIONS)

    @server.tool(annotations=_READ_ONLY)
    def anchor_recover(max_chars: int = 6000) -> str:
        """The project's current state: Git, the last checkpoint and what changed since, decisions
        and constraints in force, open tasks and proposals waiting for review."""
        return render_recover(gather(project.root()), datetime.now(UTC), max_chars=max(1000, min(max_chars, 10_000)))

    @server.tool(annotations=_READ_ONLY)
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
        service.log_event(EventKind.CONTEXT_DELIVERED, delivery_data(package))
        return render(package)

    @server.tool(annotations=_READ_ONLY)
    def anchor_query(question: str, limit: int = 8, include_archived: bool = False) -> str:
        """Full-text search over the project's records. Natural-language questions work.
        Returns one line per record: ID, status and title, with the matching text."""
        index = RecordIndex(project.root())
        index.sync()
        statuses = None if include_archived else ("proposed", "active")
        result = index.search(question, statuses=statuses, limit=max(1, min(limit, 25)))
        if not result.hits:
            return "No matches."
        lines = [] if result.all_words else ["No record has all the words; these have some of them."]
        for hit in result.hits:
            lines.append(f"{hit.id}  {hit.status}  {hit.title}")
            if "[" in hit.snippet:
                lines.append(f"    {' '.join(hit.snippet.split())}")
        return "\n".join(lines)

    @server.tool(annotations=_READ_ONLY)
    def anchor_show(record_id: str) -> str:
        """One record in full, by its ID (for example dec_01...)."""
        from anchor.interfaces.cli import _render
        from anchor.store.record_store import read_record_text
        from anchor.store.records import parse_record

        root = project.root()
        matches = sorted(RecordStore(root).base.rglob(f"{record_id.strip()}.md"))
        if not matches or not re.fullmatch(r"[a-z]{3}_[0-9A-Z]{26}", record_id.strip()):
            raise ToolError(f"no record with id {record_id}")
        return _render(parse_record(read_record_text(matches[0])))

    @server.tool(annotations=_WRITES)
    def anchor_propose(
        record_type: str,
        title: str,
        body: str = "",
        importance: int = 3,
        source: str | None = None,
        category: str | None = None,
    ) -> str:
        """Propose a record for the user to review: a decision (memory.decision), a constraint
        (policy.constraint), a task (task.item) or a note (memory.note). It starts as proposed and
        has no effect until the user accepts it. `source` says where it comes from (file, commit, URL)."""
        try:
            record = project.service().propose(
                record_type=record_type, title=title, body=body, importance=importance, source=source,
                category=category,
            )
        except ValueError as error:  # validación del registro (tipo, importancia…)
            raise ToolError(f"invalid proposal: {error}") from None
        return f"proposed {record.id}: {record.title}\nThe user can review it with /anchor:review."

    @server.tool(annotations=_WRITES)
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

    @server.tool(annotations=_WRITES)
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
    actor = os.environ.get("ANCHOR_ACTOR") or "agent:claude-code:unknown"
    build_server(start, actor).run("stdio")
    return 0
