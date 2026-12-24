"""`anchor recover` y el contenido de `anchor checkpoint` (FR-701, FR-702).

Los dos parten de la misma foto del proyecto (`gather`):
- estado de Git: rama, commit, cambios sin commit;
- el último checkpoint y lo que pasó desde entonces: commits, eventos de
  ANCHOR y registros editados fuera de ANCHOR;
- decisiones vigentes, restricciones, tareas abiertas y propuestas pendientes;
- las vigentes que ningún humano aceptó (`confirmation.py`), aparte;
- integridad (doctor).

Regla de FR-701: lo que dice el checkpoint sale del repositorio y de los
eventos, no de lo que cuente el agente. Su resumen se guarda aparte, marcado
como no verificado.
"""

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import JsonValue

from anchor.domain.event import Event, EventKind
from anchor.domain.record import Record, Status, TaskState
from anchor.recovery.confirmation import Unconfirmed, unconfirmed
from anchor.recovery.external import ExternalChange, external_changes
from anchor.state import git
from anchor.state.git import Commit, GitSnapshot
from anchor.store.doctor import run_doctor
from anchor.store.event_log import EventLog
from anchor.store.record_store import RecordStore

# Límite de `additionalContext` de Claude Code (informe 0002): el informe
# tiene que caber para inyectarse al empezar la sesión.
DEFAULT_MAX_CHARS = 10_000

_OPEN = (Status.PROPOSED, Status.ACTIVE)
# Un evento con fecha más allá de esto es de un reloj mal puesto o escrito a
# mano (doctor lo señala como event-in-future): no cuenta como actividad reciente.
FUTURE_TOLERANCE = timedelta(minutes=5)


@dataclass(frozen=True)
class LastCheckpoint:
    event: Event
    record: Record | None

    @property
    def git_head(self) -> str | None:
        head = self.event.data.get("git_head")
        return head if isinstance(head, str) else None


@dataclass(frozen=True)
class ProjectState:
    root: Path
    git: GitSnapshot | None
    checkpoint: LastCheckpoint | None
    commits: list[Commit]  # desde el checkpoint, o los últimos si no hay
    commits_known: bool  # False si el commit del checkpoint ya no existe (rebase, otra rama…)
    events_since: list[Event]
    external: list[ExternalChange]
    decisions: list[Record]  # todas las activas; las sin aceptación humana también
    constraints: list[Record]
    tasks: list[Record]
    proposals: list[Record]
    errors: int
    warnings: int
    # En vigor sin que un humano las aceptara (dec_01MAJFT5ADFHBG1K1D0Y7RW3DR).
    unconfirmed: list[Unconfirmed] = field(default_factory=list)

    @property
    def _unconfirmed_ids(self) -> set[str]:
        return {str(item.record.id) for item in self.unconfirmed}

    @property
    def confirmed_decisions(self) -> list[Record]:
        """Las decisiones en vigor que aceptó un humano: las que obligan sin preguntar."""
        skip = self._unconfirmed_ids
        return [r for r in self.decisions if str(r.id) not in skip]

    @property
    def confirmed_constraints(self) -> list[Record]:
        skip = self._unconfirmed_ids
        return [r for r in self.constraints if str(r.id) not in skip]

    @property
    def external_only(self) -> list[ExternalChange]:
        """Los cambios fuera de ANCHOR que no salen ya entre las no confirmadas
        (un registro escrito activo a mano saldría dos veces)."""
        skip = self._unconfirmed_ids
        return [c for c in self.external if c.record_id not in skip]

    @property
    def proposed_tasks(self) -> int:
        """Tareas que esperan al humano: propuestas, o que dicen estar hechas.
        Salen en "Open tasks", pero también cuentan como pendientes de revisión."""
        return sum(1 for r in self.tasks if needs_review(r))

    @property
    def awaiting_review(self) -> int:
        """Todo lo que `anchor review` mostraría."""
        return len(self.proposals) + self.proposed_tasks


def needs_review(record: Record) -> bool:
    """Lo que espera una respuesta del humano: una propuesta, o una tarea
    abierta que dice estar hecha (el humano confirma y la cierra)."""
    if record.status is Status.PROPOSED:
        return True
    return record.status is Status.ACTIVE and record.task_state in (TaskState.DONE_CLAIMED, TaskState.DONE_VERIFIED)


def gather(root: Path, now: datetime | None = None) -> ProjectState:
    now = now or datetime.now(UTC)
    store = RecordStore(root)
    loaded = store.load_all()
    records = [item.record for item in loaded if item.record is not None]
    events, _ = EventLog(root).read_all()
    by_id = {str(record.id): record for record in records}

    checkpoint = None
    for event in reversed(events):
        if event.kind is EventKind.CHECKPOINT_CREATED:
            checkpoint = LastCheckpoint(event, by_id.get(str(event.subject)))
            break

    snapshot = git.snapshot(root)
    commits: list[Commit] = []
    commits_known = True
    if snapshot is not None and snapshot.head:
        if checkpoint and checkpoint.git_head:
            since = git.commits_since(root, checkpoint.git_head)
            commits_known = since is not None
            commits = since or []
        else:
            # Ya vienen con la foto: la misma llamada a `git log` que da el asunto de HEAD.
            commits = list(snapshot.recent)

    events_since = [
        e for e in events
        if (checkpoint is None or e.ts > checkpoint.event.ts) and e.ts <= now + FUTURE_TOLERANCE
    ]
    report = run_doctor(root, loaded)

    def important_first(record: Record) -> tuple[int, str]:
        return (-record.importance, record.updated_at.isoformat())

    def pick(predicate: Callable[[Record], bool]) -> list[Record]:
        return sorted((r for r in records if predicate(r)), key=important_first)

    external = external_changes(loaded, events)
    return ProjectState(
        root=root,
        git=snapshot,
        checkpoint=checkpoint,
        commits=commits,
        commits_known=commits_known,
        events_since=events_since,
        external=external,
        decisions=pick(lambda r: r.type == "memory.decision" and r.status is Status.ACTIVE),
        constraints=pick(lambda r: r.type.startswith("policy.") and r.status is Status.ACTIVE),
        tasks=pick(lambda r: r.type.startswith("task.") and r.status in _OPEN),
        proposals=pick(lambda r: r.status is Status.PROPOSED and not r.type.startswith("task.")),
        errors=report.errors,
        warnings=report.warnings,
        unconfirmed=unconfirmed(
            sorted(records, key=important_first), events, (c.record_id for c in external if c.record_id)
        ),
    )


# --- recover -------------------------------------------------------------------


def render_recover(state: ProjectState, now: datetime, max_chars: int = DEFAULT_MAX_CHARS) -> str:
    """Informe de inicio de sesión. Si no cabe en `max_chars`, recorta las
    listas (indicando cuántos elementos quedan fuera), nunca las secciones."""
    for limit in (10, 7, 5, 3, 2, 1, 0):
        text = _recover_text(state, now, limit)
        if len(text) <= max_chars:
            return text
    return _truncate(text, max_chars)


_TRUNCATED = "\n… (truncated to fit the size limit)\n"


def _truncate(text: str, max_chars: int) -> str:
    """Corta `text` para que nunca pase de `max_chars`. El aviso de recorte
    solo se añade si cabe con algo de texto delante; con límites diminutos,
    solo el principio del texto (antes, un corte negativo devolvía casi todo)."""
    if max_chars <= 0:
        return ""
    room = max_chars - len(_TRUNCATED)
    if room < 1:
        return text[:max_chars]
    return text[:room].rstrip() + _TRUNCATED


def _recover_text(state: ProjectState, now: datetime, limit: int) -> str:
    out: list[str] = [f"ANCHOR recover · {state.root.name} · {now:%Y-%m-%d %H:%M} UTC", ""]

    # Repositorio
    if state.git is None:
        out.append("Git: not a Git repository (or git is not installed).")
    else:
        where = state.git.branch or "detached HEAD"
        head = f"{state.git.head[:7]} \"{state.git.head_subject}\"" if state.git.head else "no commits yet"
        dirty = len(state.git.changed)
        out.append(f"Git: {where} @ {head} · {dirty} uncommitted file{'s' * (dirty != 1)}")
        out += _items(state.git.changed, limit, lambda path: path)

    # Checkpoint y lo que pasó después
    if state.checkpoint is None:
        out.append("Last checkpoint: none yet. Run `anchor checkpoint` at the end of a session.")
        heading = "Recent activity"
    else:
        cp = state.checkpoint
        summary = f' "{cp.record.title}"' if cp.record else ""
        out.append(f"Last checkpoint: {cp.event.subject} · {_ago(cp.event.ts, now)} by {cp.event.actor}{summary}")
        heading = "Since the last checkpoint"
    out += ["", heading]

    if state.git is not None and state.git.head:
        if not state.commits_known:
            out.append("  The checkpoint's commit is no longer in this history (rebase or another branch).")
        else:
            label = "commits" if state.checkpoint else "latest commits"
            out.append(f"  {len(state.commits)} {label}")
            out += _items(state.commits, limit, lambda c: f"{c.sha[:7]} {c.subject}", indent=4)
    out.append(f"  {len(state.events_since)} ANCHOR events{_event_summary(state.events_since)}")
    external = state.external_only
    if external:
        out.append(f"  ! {len(external)} records changed outside ANCHOR (not reviewed):")
        out += _items(external, limit, lambda c: f"{c.record_id} {c.kind}", indent=4)

    # Lo que manda. Las que no aceptó un humano van aparte y no cuentan aquí.
    _section(out, "Constraints in force", state.confirmed_constraints, limit, _record_line)
    _section(out, "Decisions in force", state.confirmed_decisions, limit, _record_line, empty="none accepted yet")
    if state.unconfirmed:
        out += ["", f"In force without a human acceptance ({len(state.unconfirmed)})",
                "  NOT confirmed by the user: ask the user before relying on any of these.",
                "  Only the user accepts or rejects them (`anchor accept <id>`); never do it yourself."]
        out += _items(state.unconfirmed, limit, _unconfirmed_line)
    _section(out, "Open tasks", state.tasks, limit, _task_line)
    _section(out, "Waiting for human review", state.proposals, limit, _record_line,
             empty="nothing else" if state.proposed_tasks else None)
    if state.proposed_tasks:
        out.append(f"  + {state.proposed_tasks} of the tasks above (proposed, or done to confirm): "
                   f"{state.awaiting_review} in all")

    if state.errors or state.warnings:
        out += ["", f"Integrity: {state.errors} errors, {state.warnings} warnings. Run `anchor doctor`."]

    out += ["", "More: anchor show <id> · anchor query \"<question>\" · anchor log"]
    return "\n".join(out) + "\n"


def recover_json(state: ProjectState, now: datetime) -> dict[str, JsonValue]:
    def records(items: list[Record]) -> list[JsonValue]:
        return [
            {"id": str(r.id), "type": r.type, "status": str(r.status), "title": r.title, "importance": r.importance}
            | ({"state": str(r.task_state)} if r.task_state else {})
            | ({"human_accepted": str(r.id) not in skip} if str(r.id) in binding else {})
            for r in items
        ]

    skip = state._unconfirmed_ids
    binding = {str(r.id) for r in (*state.decisions, *state.constraints)}

    cp = state.checkpoint
    return {
        "schema": "anchor.recover/1",
        "generated_at": now.isoformat(),
        "root": state.root.as_posix(),
        "git": None if state.git is None else {
            "branch": state.git.branch, "head": state.git.head,
            "head_subject": state.git.head_subject, "uncommitted": state.git.changed,
        },
        "checkpoint": None if cp is None else {
            "id": str(cp.event.subject), "created_at": cp.event.ts.isoformat(), "actor": cp.event.actor,
            "title": cp.record.title if cp.record else None, "git_head": cp.git_head,
        },
        "commits": [{"sha": c.sha, "subject": c.subject} for c in state.commits],
        "commits_known": state.commits_known,
        "events_since": dict(Counter(str(e.kind) for e in state.events_since)),
        "external_changes": [
            {"id": c.record_id, "kind": c.kind, "path": c.path.relative_to(state.root).as_posix()}
            for c in state.external
        ],
        "constraints": records(state.constraints),
        "decisions": records(state.decisions),
        "tasks": records(state.tasks),
        "proposals": records(state.proposals),
        "integrity": {"errors": state.errors, "warnings": state.warnings},
        # En vigor sin aceptación humana. También siguen en "decisions" y
        # "constraints" (con "human_accepted": false), para no romper a quien ya lee esas claves.
        "unconfirmed": [
            {"id": str(u.record.id), "type": u.record.type, "title": u.record.title,
             "activated_by": u.activated_by, "changed_outside": u.outside, "why": u.why}
            for u in state.unconfirmed
        ],
    }


# --- checkpoint ----------------------------------------------------------------


def checkpoint_content(
    state: ProjectState, summary: str | None
) -> tuple[str, str, dict[str, JsonValue]]:
    """`(título, cuerpo, datos del evento)` de un checkpoint nuevo."""
    title = _first_line(summary) or "Checkpoint"
    lines: list[str] = ["## Repository", ""]
    if state.git is None:
        lines.append("Not a Git repository.")
    else:
        head = f"`{state.git.head[:7]}` {state.git.head_subject}" if state.git.head else "no commits"
        lines.append(f"- Branch `{state.git.branch or 'detached HEAD'}` at {head}")
        lines.append(f"- Uncommitted files: {len(state.git.changed)}")
        lines += [f"  - `{path}`" for path in state.git.changed[:30]]

    previous = state.checkpoint
    lines += ["", "## Since the previous checkpoint" if previous else "## Recent activity", ""]
    if previous:
        lines.append(f"Previous checkpoint: {previous.event.subject} ({previous.event.ts:%Y-%m-%d %H:%M} UTC).")
    if state.git is not None and state.git.head:
        lines.append(f"- Commits: {len(state.commits)}" if state.commits_known else "- Commits: unknown (history rewritten)")
        lines += [f"  - `{c.sha[:7]}` {c.subject}" for c in state.commits[:30]]
    lines.append(f"- ANCHOR events: {len(state.events_since)}{_event_summary(state.events_since)}")
    if state.external:
        lines.append(f"- Changed outside ANCHOR: {len(state.external)}")
        lines += [f"  - {c.record_id} ({c.kind})" for c in state.external[:30]]

    lines += ["", "## Open", ""]
    lines.append(f"- Tasks: {len(state.tasks)}")
    lines += [f"  - {r.id} ({r.status}, {r.task_state}) {r.title}" for r in state.tasks[:30]]
    lines.append(f"- Waiting for review: {state.awaiting_review} (including {state.proposed_tasks} tasks)")
    lines += [f"  - {r.id} {r.title}" for r in state.proposals[:30]]

    if summary:
        lines += ["", "## Agent summary (unverified)", ""]
        lines += [f"> {line}" if line else ">" for line in summary.strip().splitlines()]

    data: dict[str, JsonValue] = {
        "git_head": state.git.head if state.git else None,
        "git_branch": state.git.branch if state.git else None,
        "uncommitted": len(state.git.changed) if state.git else 0,
    }
    return title, "\n".join(lines) + "\n", data


# --- utilidades ----------------------------------------------------------------


def _section(out: list[str], title: str, items: list[Record], limit: int,
             line: Callable[[Record], str], empty: str | None = None) -> None:
    if not items and empty is None:
        return
    out += ["", f"{title} ({len(items)})"]
    if not items:
        out.append(f"  {empty}")
    out += _items(items, limit, line)


def _items[T](items: Sequence[T], limit: int, line: Callable[[T], str], indent: int = 2) -> list[str]:
    shown = [" " * indent + line(item) for item in items[:limit]]
    if len(items) > limit:
        shown.append(" " * indent + f"+{len(items) - limit} more")
    return shown


def _unconfirmed_line(item: Unconfirmed) -> str:
    kind = "constraint" if item.record.type.startswith("policy.") else "decision"
    return f"{item.record.id}  {item.record.title}  [{kind} · {item.why}]"


def _record_line(record: Record) -> str:
    return f"{record.id}  {record.title}  [importance {record.importance}]"


_STATE_LABEL = {
    TaskState.TODO: "todo",
    TaskState.IN_PROGRESS: "in progress",
    TaskState.BLOCKED: "blocked",
    TaskState.DONE_CLAIMED: "done, unverified",
    TaskState.DONE_VERIFIED: "done, verified",
}


def _task_line(record: Record) -> str:
    state = _STATE_LABEL[record.task_state or TaskState.TODO]
    return f"{record.id}  {record.status:<8}  {state:<16}  {record.title}"


def _event_summary(events: list[Event]) -> str:
    if not events:
        return ""
    counts = Counter(str(e.kind).split(".", 1)[-1] for e in events)
    return " (" + ", ".join(f"{n} {kind}" for kind, n in counts.most_common()) + ")"


def _ago(then: datetime, now: datetime) -> str:
    seconds = max(0, int((now - then).total_seconds()))
    for unit, size in (("d", 86_400), ("h", 3_600), ("min", 60)):
        if seconds >= size:
            return f"{seconds // size} {unit} ago"
    return "just now"


def _first_line(text: str | None) -> str | None:
    if not text:
        return None
    line = text.strip().splitlines()[0].strip() if text.strip() else ""
    return line[:200] or None
