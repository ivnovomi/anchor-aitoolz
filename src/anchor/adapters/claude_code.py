"""Adaptador de Claude Code: hook `SessionStart` (FR-903, FR-906, FR-907).

Claude Code ejecuta `anchor hook claude-code session-start` al empezar una
sesión, al reanudarla, tras `/clear` y tras cada compactación. Por stdin llega
un JSON con `session_id`, `source`, `cwd` y, a veces, `model`. Lo que se
imprime en stdout (un JSON con `additionalContext`) entra en el contexto del
modelo antes de su primer mensaje.

Reglas:
- **Nunca rompe la sesión.** Cualquier fallo se convierte en un aviso breve
  dentro del contexto y el código de salida es 0.
- **En un proyecto sin `.anchor/` no crea nada:** solo una línea que invita a
  `/anchor:start` (instalar el plugin no debe tocar el repositorio).
- **Latido (FR-906):** registra `session.started`, así `recover` podrá saber
  más adelante si los hooks dejaron de funcionar.
- **Cabe en 10 000 caracteres**, el límite de `additionalContext`.
"""

import json
import os
import re
import shlex
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from pydantic import JsonValue

from anchor.domain.event import Event, EventKind
from anchor.domain.ids import IdKind, RecordId
from anchor.recovery.report import ProjectState, gather, render_recover
from anchor.store.event_log import EventLog
from anchor.store.project import find_project_root, load_config

ADDITIONAL_CONTEXT_LIMIT = 10_000

_NOT_ENABLED = (
    "ANCHOR is installed, but this project does not use it yet (no .anchor/ folder). "
    "Do not create one on your own. If the user wants persistent project memory, "
    "suggest the /anchor:start command."
)

_HOW_TO_USE = """\
How to work with ANCHOR in this session:
- The records in .anchor/ are the project's memory. Decisions "in force" are binding; do not contradict them without asking the user.
- Before changing files, get what applies to them: the `anchor_context` tool, or `anchor context <file>...`. It lists the decisions and constraints that cover those files.
- Before deciding something architectural, search first: `anchor query "<question>"`.
- Record decisions and tasks with `anchor propose <type> "<title>" --body "..."`. They start as proposed; only the user accepts them. Never run `anchor accept` unless the user explicitly says so.
- When you start, finish or get blocked on a task recorded in ANCHOR, update it: `anchor task <id> start|done|block --reason "..."`. `done` only records that you say it is done; the user confirms and closes it. Never run `anchor task <id> close` unless the user explicitly says so.
- At the end of the session, or when the user wraps up, run `anchor checkpoint --summary "<what was done, what is next>"`.
- In your first reply of this session, say in one short line that you have ANCHOR's briefing, and mention anything in it that needs the user (changes made outside ANCHOR, proposals waiting for review).
"""

# Solo al empezar una sesión nueva: tras compactar, reanudar o `/clear` el
# agente puede haberlo ofrecido ya, y ofrecerlo otra vez sería insistir.
_REVIEW_OFFER = """\
- {count} items are waiting for the user's review (proposals, or tasks to confirm as done). Offer to review them, once in this session. If the user's first message asks for something, do that first and make the offer at the end of that reply; otherwise make it right away. If you have a tool for multiple-choice questions (in Claude Code, `AskUserQuestion`), ask with it, with two options in the user's language: review now, or later. If they choose now, follow the `/anchor:review` skill. If they choose later, or ignore it, do not offer again in this session.
"""

_HEADERS = {
    "compact": "ANCHOR: the conversation was compacted. This is the project's state again, from its records.",
    "resume": "ANCHOR: session resumed. This is the project's current state.",
    "clear": "ANCHOR: context cleared. This is the project's state, from its records.",
}
_DEFAULT_HEADER = "ANCHOR is active in this project. This is its state, from the records in .anchor/."


def session_start(raw_input: str, environ: Mapping[str, str], now: datetime | None = None) -> str:
    """Devuelve lo que el hook imprime en stdout (siempre un JSON válido)."""
    now = now or datetime.now(UTC)
    try:
        payload = _parse(raw_input)
        root = find_project_root(_project_dir(payload, environ))
        if root is None:
            # También aquí: `/anchor:start` ejecutará `anchor` en esta sesión.
            _persist_path(environ)
            return _output(_NOT_ENABLED)
        load_config(root)

        session = RecordId.new(IdKind.SESSION)
        actor = _actor(payload)
        _heartbeat(root, session, actor, payload, now)
        _persist_env(environ, session, actor)

        source = payload.get("source") if isinstance(payload.get("source"), str) else "startup"
        header = _HEADERS.get(str(source), _DEFAULT_HEADER)
        state = gather(root)
        offer = _REVIEW_OFFER.format(count=state.awaiting_review) if source == "startup" and state.awaiting_review else ""
        fixed = f"{header}\n\n{_HOW_TO_USE}{offer}\n"
        report = render_recover(state, now, max_chars=ADDITIONAL_CONTEXT_LIMIT - len(fixed) - 50)
        return _output(fixed + report, notice=_notice(state))
    except Exception as error:  # noqa: BLE001 — un hook nunca debe romper la sesión
        message = f"ANCHOR could not prepare the session briefing ({type(error).__name__}: {error}). "
        return _output(message + "Run `anchor doctor` to check the project.", notice=f"⚓ ANCHOR: {message.strip()}")


def _notice(state: ProjectState) -> str:
    """La línea que ve el usuario (el contexto del modelo no se muestra)."""
    parts = [f"{len(state.decisions)} decisions in force", f"{len(state.tasks)} open tasks"]
    if state.awaiting_review:
        parts.append(f"{state.awaiting_review} waiting for review")
    if state.external:
        parts.append(f"{len(state.external)} changed outside ANCHOR")
    return "⚓ ANCHOR briefing loaded · " + " · ".join(parts)


def _parse(raw_input: str) -> dict[str, JsonValue]:
    try:
        value = json.loads(raw_input) if raw_input.strip() else {}
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _project_dir(payload: Mapping[str, JsonValue], environ: Mapping[str, str]) -> Path:
    for candidate in (environ.get("CLAUDE_PROJECT_DIR"), payload.get("cwd")):
        if isinstance(candidate, str) and candidate:
            return Path(candidate)
    return Path.cwd()


def _actor(payload: Mapping[str, JsonValue]) -> str:
    # `model` es opcional en SessionStart: Claude Code lo omite, por ejemplo,
    # tras `/clear` o al restaurar una conversación. Sin él, el actor es
    # honesto: `agent:claude-code:unknown`, nunca un modelo inventado.
    model = payload.get("model")
    if isinstance(model, dict):  # por si llega como objeto {"id": ...}
        model = model.get("id")
    name = re.sub(r"[^\w.\-]+", "-", model).strip("-") if isinstance(model, str) else ""
    return f"agent:claude-code:{name or 'unknown'}"


def _heartbeat(root: Path, session: RecordId, actor: str, payload: Mapping[str, JsonValue], now: datetime) -> None:
    data: dict[str, JsonValue] = {"adapter": "claude-code", "source": payload.get("source")}
    if isinstance(payload.get("session_id"), str):
        data["agent_session_id"] = payload["session_id"]
    EventLog(root).append(Event.new(kind=EventKind.SESSION_STARTED, actor=actor, session=session, data=data, now=now))


def _persist_env(environ: Mapping[str, str], session: RecordId, actor: str) -> None:
    """Con `CLAUDE_ENV_FILE`, los comandos `anchor` que ejecute el agente
    después quedan en la misma sesión y a nombre del agente, no de `human:owner`."""
    env_file = environ.get("CLAUDE_ENV_FILE")
    if not env_file:
        return
    with Path(env_file).open("a", encoding="utf-8", newline="\n") as file:
        file.write(f"export ANCHOR_SESSION={session}\nexport ANCHOR_ACTOR={actor}\n")
    _persist_path(environ)


def _persist_path(environ: Mapping[str, str]) -> None:
    """Pone la carpeta `bin/` del plugin delante en el PATH de los comandos
    que ejecute el agente. Sin esto, un `anchor` instalado antes (por ejemplo
    con `uv tool install`) gana en la shell y es una versión vieja que no lee
    los registros nuevos. El lanzador del plugin pasa su carpeta en
    `ANCHOR_PLUGIN_BIN`; fuera del plugin no se toca nada."""
    env_file, plugin_bin = environ.get("CLAUDE_ENV_FILE"), environ.get("ANCHOR_PLUGIN_BIN")
    if not env_file or not plugin_bin:
        return
    with Path(env_file).open("a", encoding="utf-8", newline="\n") as file:
        file.write(f'export PATH={shlex.quote(_posix_path(plugin_bin))}:"$PATH"\n')


def _posix_path(path: str) -> str:
    """En Windows, Git Bash convierte la variable a `C:/...` al pasarla a
    Python; en el PATH de bash el `:` de la unidad partiría la ruta, así que
    se vuelve a la forma de Git Bash (`/c/...`)."""
    if re.match(r"^[A-Za-z]:[\\/]", path):
        return "/" + path[0].lower() + path[2:].replace("\\", "/")
    return path


def _output(context: str, notice: str | None = None) -> str:
    payload: dict[str, JsonValue] = {
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context[:ADDITIONAL_CONTEXT_LIMIT]}
    }
    if notice:  # en proyectos sin ANCHOR no se muestra nada: cero ruido
        payload["systemMessage"] = notice
    return json.dumps(payload, ensure_ascii=False)


def run_from_process() -> int:
    """Punto de entrada del CLI: stdin → stdout, siempre con código 0."""
    import sys

    # Claude Code habla UTF-8; en Windows, Python <3.15 usaría la página de
    # códigos de la consola y rompería las tildes de los títulos.
    raw = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.buffer.read().decode("utf-8", "replace")
    sys.stdout.buffer.write((session_start(raw, os.environ) + "\n").encode("utf-8"))
    sys.stdout.flush()
    return 0
