"""Punto de entrada del comando `anchor`.

Comandos:
    anchor --version
    anchor init [CARPETA]           crea `.anchor/` (no sobrescribe nada)
    anchor doctor [CARPETA] [--json]  revisa todos los registros del proyecto
    anchor propose TIPO TÍTULO ...  crea un registro en estado `proposed`
    anchor accept|reject|archive ID [--reason TEXTO]
    anchor supersede VIEJO NUEVO [--reason TEXTO]
    anchor list [--status S] [--type T] [--json]   (anchor review = solo propuestas)
    anchor log [--limit N] [--json]   historial de eventos
    anchor query TEXTO [--all] [--type T] [--json]   búsqueda de texto completo
    anchor index rebuild|status       índice derivado en .anchor/cache/
    anchor recover [--json]           informe para empezar una sesión
    anchor checkpoint [--summary T]   punto de control al acabar una sesión
    anchor hook claude-code session-start   hook de Claude Code (stdin JSON → stdout JSON)
    anchor hook claude-code pre-tool-use    lo que aplica a un archivo antes de editarlo
    anchor mcp                        servidor MCP por stdio (lo lanza el agente)

Los comandos que trabajan sobre un proyecto lo buscan desde la carpeta actual
hacia arriba (o desde --project). El actor sale de --actor, de la variable
ANCHOR_ACTOR o, si no hay ninguna, es `human:owner`. Cada ejecución es una
sesión nueva salvo que ANCHOR_SESSION indique una.
    anchor check RUTA... [--json]   valida archivos de registro o carpetas
    anchor show ARCHIVO [--json]    muestra un registro
    anchor fmt RUTA... [--check]    reescribe registros en su forma canónica

Códigos de salida: 0 todo bien, 1 hay registros inválidos (o sin formatear
con --check), 2 mal uso.
"""

import argparse
import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from typing import TYPE_CHECKING

# Arriba solo lo que necesita cualquier comando (el modelo de registro lo usan
# todos, también los hooks). El resto se importa dentro de cada comando: los
# hooks de Claude Code arrancan el CLI a menudo y cada módulo cuenta.
from anchor.domain.ids import InvalidIdError, RecordId
from anchor.domain.record import ACTOR_PATTERN, Record, Status, TaskState
from anchor.interfaces.presenters import render_record
from anchor.store.project import ProjectError, find_project_root, init_project, load_config

if TYPE_CHECKING:
    from anchor.services.records import RecordService

EXIT_OK = 0
EXIT_INVALID = 1
EXIT_USAGE = 2


def main(argv: list[str] | None = None) -> int:
    """Ejecuta el CLI y devuelve el código de salida."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_request:
        # argparse llama a sys.exit() en --help, --version y errores de uso.
        return exit_request.code if isinstance(exit_request.code, int) else EXIT_USAGE

    if args.command is None:
        parser.print_usage(sys.stderr)
        return EXIT_USAGE
    try:
        return args.handler(args)
    except Exception as error:
        # Otro proceso tiene el índice más de lo que se espera (`busy_timeout`):
        # un aviso corto, no una traza. Si sqlite3 no se ha cargado, no puede ser eso.
        if "sqlite3" in sys.modules:
            from anchor.index.sqlite_index import INDEX_BUSY_MESSAGE, is_busy_error

            if is_busy_error(error):
                print(f"anchor: {INDEX_BUSY_MESSAGE}", file=sys.stderr)
                return EXIT_INVALID
        raise


class _VersionAction(argparse.Action):
    """Como `action="version"`, pero la versión se lee al pedirla: leer los
    metadatos del paquete cuesta milisegundos que los demás comandos no pagan."""

    def __init__(self, option_strings: list[str], dest: str = argparse.SUPPRESS,
                 default: str = argparse.SUPPRESS, help: str = "show program's version number and exit") -> None:
        super().__init__(option_strings=option_strings, dest=dest, default=default, nargs=0, help=help)

    def __call__(self, parser: argparse.ArgumentParser, namespace: argparse.Namespace,
                 values: object, option_string: str | None = None) -> None:
        from anchor import __version__

        print(f"anchor {__version__}")
        parser.exit()


def _positive_int(text: str) -> int:
    """Entero mayor que cero. Un límite negativo o cero no desactiva nada: es un error de uso."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {text!r}") from None
    if value <= 0:
        raise argparse.ArgumentTypeError(f"must be greater than 0, not {value}")
    return value


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="anchor", description="ANCHOR: continuidad de proyectos.")
    parser.add_argument("--version", action=_VersionAction)
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    init = commands.add_parser("init", help="create .anchor/ in a project folder")
    init.add_argument("folder", nargs="?", type=Path, default=Path("."), metavar="FOLDER")
    init.set_defaults(handler=_cmd_init)

    doctor = commands.add_parser("doctor", help="check every record of the project")
    doctor.add_argument("folder", nargs="?", type=Path, default=Path("."), metavar="FOLDER")
    doctor.add_argument("--json", action="store_true", help="machine-readable output")
    doctor.set_defaults(handler=_cmd_doctor)

    # Opciones comunes a los comandos que trabajan dentro de un proyecto.
    in_project = argparse.ArgumentParser(add_help=False)
    in_project.add_argument("--project", type=Path, default=Path("."), metavar="FOLDER",
                            help="project folder (default: search from the current folder)")
    in_project.add_argument("--actor", default=None, help="who acts, e.g. human:owner")

    propose = commands.add_parser("propose", parents=[in_project], help="create a proposed record")
    propose.add_argument("type", metavar="TYPE", help="e.g. memory.decision, task.item")
    propose.add_argument("title", metavar="TITLE")
    body = propose.add_mutually_exclusive_group()
    body.add_argument("--body", default="", help="Markdown body")
    body.add_argument("--body-file", type=Path, help="read the Markdown body from a file")
    propose.add_argument("--category")
    propose.add_argument("--scope", action="append", default=[], help="repeat for several")
    propose.add_argument("--importance", type=int, default=3, choices=range(1, 6))
    propose.add_argument("--source", help="where this comes from (file, URL...)")
    propose.set_defaults(handler=_cmd_propose)

    for name, help_text in [("accept", "activate a proposed record"),
                            ("reject", "reject a proposed record"),
                            ("archive", "archive an active record")]:
        command = commands.add_parser(name, parents=[in_project], help=help_text)
        command.add_argument("id", metavar="ID")
        command.add_argument("--reason")
        command.set_defaults(handler=_cmd_transition, operation=name)

    task = commands.add_parser("task", parents=[in_project], help="move a task: start, block, done, reopen or close")
    task.add_argument("id", metavar="ID")
    task.add_argument("action", choices=list(_TASK_ACTIONS), metavar="ACTION",
                      help="start, block, done (claimed, not verified), reopen, or close (a human confirms it is done)")
    task.add_argument("--reason")
    task.set_defaults(handler=_cmd_task)

    supersede = commands.add_parser("supersede", parents=[in_project], help="replace a record with another")
    supersede.add_argument("old", metavar="OLD_ID")
    supersede.add_argument("new", metavar="NEW_ID")
    supersede.add_argument("--reason")
    supersede.set_defaults(handler=_cmd_supersede)

    for name, help_text in [("list", "list records"), ("review", "list proposed records")]:
        listing = commands.add_parser(name, parents=[in_project], help=help_text)
        if name == "list":
            listing.add_argument("--status", choices=[str(s) for s in Status])
        listing.add_argument("--type", dest="record_type", help="type or family, e.g. memory")
        listing.add_argument("--json", action="store_true", help="machine-readable output")
        listing.set_defaults(handler=_cmd_list, review=name == "review")

    query = commands.add_parser("query", parents=[in_project], help="full-text search over records")
    query.add_argument("text", nargs="+", metavar="TEXT")
    query.add_argument("--all", action="store_true", help="include superseded, rejected and archived records")
    query.add_argument("--status", choices=[str(s) for s in Status], help="only this status")
    query.add_argument("--type", dest="record_type", help="type or family, e.g. memory")
    query.add_argument("--limit", type=int, default=10)
    query.add_argument("--json", action="store_true", help="machine-readable output")
    query.set_defaults(handler=_cmd_query)

    index = commands.add_parser("index", help="manage the derived search index")
    index_commands = index.add_subparsers(dest="index_command", required=True, metavar="ACTION")
    for name, help_text in [("rebuild", "delete the index and build it from the files"),
                            ("status", "compare the index with the files, without changing it")]:
        action = index_commands.add_parser(name, parents=[in_project], help=help_text)
        action.add_argument("--json", action="store_true", help="machine-readable output")
        action.set_defaults(handler=_cmd_index, action=name)

    recover = commands.add_parser("recover", parents=[in_project], help="session-start briefing")
    # Sin valor, el límite por omisión del informe (DEFAULT_MAX_CHARS), que se lee al usarlo.
    recover.add_argument("--max-chars", type=_positive_int, default=None, help="size limit of the text report")
    recover.add_argument("--json", action="store_true", help="machine-readable output")
    recover.set_defaults(handler=_cmd_recover)

    context = commands.add_parser("context", parents=[in_project],
                                  help="what to know before touching some files or doing a task")
    context.add_argument("files", nargs="*", metavar="FILE", help="files about to be read or changed")
    context.add_argument("--task", help="a task ID, or a short description of the work")
    context.add_argument("--budget", type=int, default=4000, help="size limit in estimated tokens (default 4000)")
    context.add_argument("--json", action="store_true", help="machine-readable output (anchor.context/1)")
    context.set_defaults(handler=_cmd_context)

    checkpoint = commands.add_parser("checkpoint", parents=[in_project], help="record the state at the end of a session")
    summary = checkpoint.add_mutually_exclusive_group()
    summary.add_argument("--summary", help="what was done, in your words (stored as unverified)")
    summary.add_argument("--summary-file", type=Path, help="read the summary from a file")
    checkpoint.set_defaults(handler=_cmd_checkpoint)

    hook = commands.add_parser("hook", help="entry point for agent hooks (reads JSON on stdin)")
    hook.add_argument("agent", choices=["claude-code"])
    hook.add_argument("event", choices=["session-start", "pre-tool-use"])
    hook.set_defaults(handler=_cmd_hook)

    mcp = commands.add_parser("mcp", help="run the MCP server on stdio (started by the agent)")
    mcp.add_argument("--project", type=Path, default=None, help="project folder (default: $CLAUDE_PROJECT_DIR or here)")
    mcp.set_defaults(handler=_cmd_mcp)

    log = commands.add_parser("log", parents=[in_project], help="show the event history")
    log.add_argument("--limit", type=int, default=20)
    log.add_argument("--json", action="store_true", help="machine-readable output")
    log.set_defaults(handler=_cmd_log)

    check = commands.add_parser("check", help="validate record files or folders")
    check.add_argument("paths", nargs="+", type=Path, metavar="PATH")
    check.add_argument("--json", action="store_true", help="machine-readable output")
    check.set_defaults(handler=_cmd_check)

    show = commands.add_parser("show", help="show one record, by file or by ID")
    show.add_argument("path", type=Path, metavar="FILE|ID")
    show.add_argument("--project", type=Path, default=Path.cwd(), help="where to look an ID up (default: here)")
    show.add_argument("--json", action="store_true", help="machine-readable output")
    show.set_defaults(handler=_cmd_show)

    fmt = commands.add_parser("fmt", help="rewrite records in canonical form")
    fmt.add_argument("paths", nargs="+", type=Path, metavar="PATH")
    fmt.add_argument("--check", action="store_true", help="only report, do not write")
    fmt.set_defaults(handler=_cmd_fmt)

    return parser


# --- init y doctor -------------------------------------------------------------


def _cmd_init(args: argparse.Namespace) -> int:
    if not args.folder.is_dir():
        print(f"anchor: folder not found: {args.folder}", file=sys.stderr)
        return EXIT_USAGE

    report = init_project(args.folder)
    for path in report.created:
        print(f"created  {path.as_posix()}")
    if report.created:
        print(f"\nANCHOR project ready ({len(report.created)} created, {len(report.kept)} already existed)")
    else:
        print("Nothing to do: .anchor/ is already complete.")
    return EXIT_OK


def _cmd_doctor(args: argparse.Namespace) -> int:
    root = find_project_root(args.folder)
    if root is None:
        print(f"anchor: no .anchor/ found in {args.folder.resolve()} or its parents; run `anchor init`", file=sys.stderr)
        return EXIT_USAGE
    try:
        load_config(root)
    except ProjectError as error:
        print(f"anchor: {error}", file=sys.stderr)
        return EXIT_INVALID

    from anchor.domain.integrity import Issue, Severity
    from anchor.index.sqlite_index import RecordIndex
    from anchor.store.doctor import Finding, run_doctor

    report = run_doctor(root)
    index_status = RecordIndex(root).status()
    if index_status.exists and not index_status.fresh:
        changes = (f"{len(index_status.new)} new, {len(index_status.modified)} modified, "
                   f"{len(index_status.deleted)} deleted")
        message = f"search index is out of date ({changes}); `anchor query` or `anchor index rebuild` updates it"
        report.findings.append(Finding(Issue(Severity.WARNING, "stale-index", message), RecordIndex(root).path))

    def where(path: Path | None) -> str | None:
        return path.relative_to(root).as_posix() if path else None

    if args.json:
        payload = {
            "schema": "anchor.doctor/1",
            "root": root.as_posix(),
            "files": report.files,
            "valid": report.valid,
            "errors": report.errors,
            "warnings": report.warnings,
            "findings": [
                {
                    "severity": str(f.issue.severity),
                    "code": f.issue.code,
                    "message": f.issue.message,
                    "record": str(f.issue.record) if f.issue.record else None,
                    "path": where(f.path),
                }
                for f in report.findings
            ],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"project  {root.as_posix()}")
        print(f"records  {report.files} files, {report.valid} valid\n")
        def subject_of(finding: "Finding") -> str:
            return where(finding.path) or str(finding.issue.record or "")

        last_subject = None
        # Ordenados por archivo (sorted es estable) para escribir cada uno una vez.
        for finding in sorted(report.findings, key=subject_of):
            subject = subject_of(finding)
            if subject != last_subject:
                print(subject)
                last_subject = subject
            label = "ERROR" if finding.issue.severity == "error" else "warn "
            print(f"  {label}  [{finding.issue.code}] {finding.issue.message}")
        if not report.findings:
            print("No problems found.")
        else:
            print(f"\n{report.errors} errors, {report.warnings} warnings")

    return EXIT_INVALID if report.errors else EXIT_OK


# --- ciclo de vida -------------------------------------------------------------


class _UsageError(Exception):
    """Error de uso del CLI: se informa en stderr y se sale con código 2."""


def _project_root(args: argparse.Namespace) -> Path:
    root = find_project_root(args.project)
    if root is None:
        raise _UsageError(f"no .anchor/ found in {args.project.resolve()} or its parents; run `anchor init`")
    try:
        load_config(root)
    except ProjectError as error:
        raise _UsageError(str(error)) from None
    return root


def _service(args: argparse.Namespace) -> "RecordService":
    from anchor.services.records import RecordService, Session

    actor = args.actor or os.environ.get("ANCHOR_ACTOR") or "human:owner"
    if not re.fullmatch(ACTOR_PATTERN, actor):
        raise _UsageError(f"invalid actor {actor!r}: use human:<alias> or agent:<adapter>:<model>")
    try:
        session = Session.start(actor, os.environ.get("ANCHOR_SESSION") or None)
    except (InvalidIdError, ValueError) as error:
        raise _UsageError(f"invalid ANCHOR_SESSION: {error}") from None
    return RecordService(_project_root(args), session)


def _parse_id(text: str) -> RecordId:
    try:
        return RecordId.parse(text)
    except InvalidIdError as error:
        raise _UsageError(str(error)) from None


def _os_reason(error: OSError) -> str:
    where = f"{error.filename}: " if error.filename else ""
    return f"{where}{error.strerror or error}"


def _run(action: Callable[[], int]) -> int:
    """Ejecuta un comando traduciendo los errores esperados a mensajes y códigos."""
    from anchor.domain.lifecycle import TransitionError
    from anchor.services.records import EventNotLoggedError, RecordNotFoundError
    from anchor.store.records import RecordFormatError

    try:
        return action()
    except _UsageError as error:
        print(f"anchor: {error}", file=sys.stderr)
        return EXIT_USAGE
    except (RecordNotFoundError, TransitionError) as error:
        print(f"anchor: {error}", file=sys.stderr)
        return EXIT_INVALID
    except RecordFormatError as error:
        print(f"anchor: {error}", file=sys.stderr)
        return EXIT_INVALID
    except EventNotLoggedError as error:
        print(f"anchor: {error}", file=sys.stderr)
        return EXIT_INVALID
    except OSError as error:
        print(f"anchor: {_os_reason(error)}", file=sys.stderr)
        return EXIT_USAGE


def _cmd_propose(args: argparse.Namespace) -> int:
    def action() -> int:
        service = _service(args)
        body = args.body_file.read_text(encoding="utf-8") if args.body_file else args.body
        record = service.propose(
            record_type=args.type, title=args.title, body=body, category=args.category,
            scope=args.scope, importance=args.importance, source=args.source,
        )
        path = service.store.path_for(record).relative_to(service.store.root).as_posix()
        print(f"proposed  {record.id}  {path}")
        return EXIT_OK
    return _run(action)


def _cmd_transition(args: argparse.Namespace) -> int:
    def action() -> int:
        service = _service(args)
        operation = getattr(service, args.operation)
        record = operation(_parse_id(args.id), reason=args.reason)
        print(f"{record.status:<10}  {record.id}  {record.title}")
        return EXIT_OK
    return _run(action)


_TASK_ACTIONS = {
    "start": TaskState.IN_PROGRESS,
    "block": TaskState.BLOCKED,
    "done": TaskState.DONE_CLAIMED,
    "reopen": TaskState.IN_PROGRESS,
    "close": None,
}


def _cmd_task(args: argparse.Namespace) -> int:
    def action() -> int:
        service = _service(args)
        record_id = _parse_id(args.id)
        state = _TASK_ACTIONS[args.action]
        if state is None:
            record = service.close_task(record_id, reason=args.reason)
        else:
            record = service.move_task(record_id, state, reason=args.reason)
        print(f"{record.status:<10}  {record.task_state:<13}  {record.id}  {record.title}")
        return EXIT_OK
    return _run(action)


def _cmd_supersede(args: argparse.Namespace) -> int:
    def action() -> int:
        service = _service(args)
        old, new = service.supersede(_parse_id(args.old), _parse_id(args.new), reason=args.reason)
        print(f"superseded  {old.id}  {old.title}")
        print(f"active      {new.id}  {new.title}")
        return EXIT_OK
    return _run(action)


def _cmd_list(args: argparse.Namespace) -> int:
    def action() -> int:
        from anchor.recovery.report import needs_review
        from anchor.store.record_store import RecordStore

        root = _project_root(args)
        records = [item.record for item in RecordStore(root).load_all() if item.record is not None]
        if args.review:
            records = [r for r in records if needs_review(r)]
        elif args.status:
            records = [r for r in records if r.status == args.status]
        if args.record_type:
            records = [r for r in records if r.type == args.record_type or r.type.startswith(args.record_type + ".")]
        records.sort(key=lambda r: r.id)

        if args.json:
            rows = [
                {"id": str(r.id), "status": str(r.status), "type": r.type, "title": r.title}
                | ({"state": str(r.task_state)} if r.task_state else {})
                for r in records
            ]
            print(json.dumps(rows, indent=2, ensure_ascii=False))
        elif not records:
            print("No records." if not args.review else "No proposals waiting for review.")
        else:
            for r in records:
                state = f"  [{r.task_state}]" if r.task_state else ""
                print(f"{r.id}  {r.status:<10}  {r.type:<18}  {r.title}{state}")
        return EXIT_OK
    return _run(action)


def _cmd_log(args: argparse.Namespace) -> int:
    def action() -> int:
        from anchor.store.event_log import EventLog

        events, bad = EventLog(_project_root(args)).read_all()
        shown = events[-args.limit :] if args.limit > 0 else events
        if args.json:
            print(json.dumps([e.model_dump(mode="json", by_alias=True) for e in shown], indent=2, ensure_ascii=False))
        else:
            for e in shown:
                reason = f"  ({e.data['reason']})" if "reason" in e.data else ""
                print(f"{e.ts:%Y-%m-%d %H:%M:%S}  {e.kind:<18}  {e.subject}  {e.actor}{reason}")
            if not shown:
                print("No events yet.")
        for line in bad:
            print(f"anchor: unreadable event {line.path.name}:{line.line}: {line.problem}", file=sys.stderr)
        return EXIT_INVALID if bad else EXIT_OK
    return _run(action)


def _cmd_query(args: argparse.Namespace) -> int:
    from anchor.index.sqlite_index import LIVE_STATUSES, RecordIndex

    def action() -> int:
        index = RecordIndex(_project_root(args))
        index.sync()  # el índice es una caché: se pone al día antes de buscar
        if args.status:
            statuses: tuple[str, ...] | None = (args.status,)
        else:
            statuses = None if args.all else tuple(LIVE_STATUSES)
        result = index.search(" ".join(args.text), statuses=statuses, record_type=args.record_type, limit=args.limit)
        hits = result.hits
        if args.json:
            rows = [
                {"id": h.id, "status": h.status, "type": h.type, "title": h.title,
                 "importance": h.importance, "path": h.path, "snippet": h.snippet, "score": round(h.score, 4)}
                for h in hits
            ]
            print(json.dumps({"schema": "anchor.query/1", "query": " ".join(args.text),
                              "all_words": result.all_words, "hits": rows},
                             indent=2, ensure_ascii=False))
        elif not hits:
            print("No matches." + ("" if args.all else " (use --all to include superseded and archived records)"))
        else:
            if not result.all_words:
                print("No record has all the words; showing records with some of them.\n")
            for h in hits:
                print(f"{h.id}  {h.status:<10}  {h.title}")
                if "[" in h.snippet:  # la coincidencia está en el cuerpo
                    print(f"    {' '.join(h.snippet.split())}")
        return EXIT_OK
    return _run(action)


def _cmd_index(args: argparse.Namespace) -> int:
    from anchor.index.sqlite_index import RecordIndex

    def action() -> int:
        index = RecordIndex(_project_root(args))
        if args.action == "rebuild":
            report = index.rebuild()
            payload = {"schema": "anchor.index/1", "action": "rebuild", "indexed": report.added,
                       "invalid": report.invalid}
            text = f"Index rebuilt: {report.added} files ({report.invalid} invalid, not searchable)."
            code = EXIT_OK
        else:
            status = index.status()
            payload = {"schema": "anchor.index/1", "action": "status", "exists": status.exists,
                       "fresh": status.fresh, "new": status.new, "modified": status.modified,
                       "deleted": status.deleted}
            if not status.exists:
                text = "No index yet: `anchor query` or `anchor index rebuild` creates it."
            elif status.fresh:
                text = "Index is up to date."
            else:
                lines = [f"{label:<9}{path}" for label, paths in
                         (("new", status.new), ("modified", status.modified), ("deleted", status.deleted))
                         for path in paths]
                text = "Index is out of date:\n  " + "\n  ".join(lines)
            code = EXIT_OK if status.fresh or not status.exists else EXIT_INVALID
        print(json.dumps(payload, indent=2, ensure_ascii=False) if args.json else text)
        return code
    return _run(action)


def _cmd_recover(args: argparse.Namespace) -> int:
    from anchor.recovery.report import DEFAULT_MAX_CHARS, gather, recover_json, render_recover

    def action() -> int:
        state = gather(_project_root(args))
        now = datetime.now(UTC)
        if args.json:
            print(json.dumps(recover_json(state, now), indent=2, ensure_ascii=False))
        else:
            max_chars = DEFAULT_MAX_CHARS if args.max_chars is None else args.max_chars
            print(render_recover(state, now, max_chars=max_chars), end="")
        return EXIT_OK
    return _run(action)


def _cmd_context(args: argparse.Namespace) -> int:
    from anchor.context.engine import ContextError, build, delivery_data, render
    from anchor.domain.event import EventKind

    def action() -> int:
        service = _service(args)
        try:
            # Las rutas relativas son relativas a la carpeta actual, como en
            # cualquier comando de terminal, no a la raíz del proyecto.
            files = [str(Path.cwd() / file) for file in args.files]
            package = build(service.store.root, files=files, task=args.task, budget=args.budget)
        except ContextError as error:
            raise _UsageError(str(error)) from None
        try:
            service.log_event(EventKind.CONTEXT_DELIVERED, delivery_data(package))
        except OSError as error:  # anotar la entrega no puede impedir leer
            print(f"anchor: warning: could not log the delivery: {_os_reason(error)}", file=sys.stderr)
        if args.json:
            print(json.dumps(package.to_json(), indent=2, ensure_ascii=False))
        else:
            print(render(package), end="")
        return EXIT_OK
    return _run(action)


def _cmd_checkpoint(args: argparse.Namespace) -> int:
    from anchor.recovery.report import checkpoint_content, gather

    def action() -> int:
        service = _service(args)
        summary = args.summary_file.read_text(encoding="utf-8") if args.summary_file else args.summary
        title, body, data = checkpoint_content(gather(service.store.root), summary)
        record = service.record_checkpoint(title=title, body=body, data=data)
        path = service.store.path_for(record).relative_to(service.store.root).as_posix()
        print(f"checkpoint  {record.id}  {path}")
        return EXIT_OK
    return _run(action)


def _cmd_hook(args: argparse.Namespace) -> int:
    from anchor.adapters import claude_code

    return claude_code.run_from_process(args.event)


def _cmd_mcp(args: argparse.Namespace) -> int:
    from anchor.interfaces import mcp_server  # solo aquí se carga el SDK de MCP

    return mcp_server.run(args.project)


# --- check -------------------------------------------------------------------


@dataclass(frozen=True)
class CheckResult:
    path: Path
    problems: list[str]

    @property
    def valid(self) -> bool:
        return not self.problems


def _cmd_check(args: argparse.Namespace) -> int:
    files = _collect_files(args.paths)
    if files is None:
        return EXIT_USAGE

    results = [_check_file(path) for path in files]
    invalid = [r for r in results if not r.valid]

    if args.json:
        payload = {
            "schema": "anchor.check/1",
            "valid": len(results) - len(invalid),
            "invalid": len(invalid),
            "files": [
                {"path": r.path.as_posix(), "valid": r.valid, "problems": r.problems}
                for r in results
            ],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        for result in results:
            print(f"{'ok  ' if result.valid else 'FAIL'}  {result.path.as_posix()}")
            for problem in result.problems:
                print(f"        - {problem}")
        print(f"\n{len(results) - len(invalid)} valid, {len(invalid)} invalid")

    return EXIT_INVALID if invalid else EXIT_OK


def _collect_files(paths: list[Path]) -> list[Path] | None:
    """Expande carpetas a sus `.md` (recursivo). `None` si alguna ruta no existe."""
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files.extend(sorted(path.rglob("*.md")))
        elif path.is_file():
            files.append(path)
        else:
            print(f"anchor: path not found: {path}", file=sys.stderr)
            return None
    return files


def _check_file(path: Path) -> CheckResult:
    from anchor.store.records import RecordFormatError

    try:
        record = _read_record(path)
    except RecordFormatError as error:
        return CheckResult(path, error.problems)

    problems = []
    if path.stem != str(record.id):
        problems.append(f"file name must be '{record.id}.md'")
    return CheckResult(path, problems)


def _read_record(path: Path) -> Record:
    """Lee y valida un archivo. Los errores de lectura también son `RecordFormatError`."""
    from anchor.store.record_store import read_record_text
    from anchor.store.records import parse_record

    return parse_record(read_record_text(path))


# --- fmt ---------------------------------------------------------------------


def _cmd_fmt(args: argparse.Namespace) -> int:
    from anchor.store.files import write_text_atomic
    from anchor.store.record_store import read_record_text
    from anchor.store.records import RecordFormatError, dump_record, parse_record

    files = _collect_files(args.paths)
    if files is None:
        return EXIT_USAGE

    changed = failed = 0
    for path in files:
        try:
            original = read_record_text(path)
            canonical = dump_record(parse_record(original))
        except RecordFormatError as error:
            failed += 1
            print(f"FAIL  {path.as_posix()}")
            for problem in error.problems:
                print(f"        - {problem}")
            continue

        if canonical == original:
            continue
        changed += 1
        if args.check:
            print(f"would reformat  {path.as_posix()}")
        else:
            write_text_atomic(path, canonical)
            print(f"reformatted     {path.as_posix()}")

    verb = "would be reformatted" if args.check else "reformatted"
    unchanged = len(files) - changed - failed
    print(f"\n{changed} {verb}, {unchanged} unchanged, {failed} invalid")
    return EXIT_INVALID if failed or (args.check and changed) else EXIT_OK


# --- show --------------------------------------------------------------------


def _cmd_show(args: argparse.Namespace) -> int:
    from anchor.store.records import RecordFormatError

    requested: RecordId | None = None
    if not args.path.exists():
        found = _path_for_id(str(args.path), args.project)
        if found is None:
            print(f"anchor: no record file or ID: {args.path.as_posix()}", file=sys.stderr)
            return EXIT_USAGE
        requested, args.path = found
    try:
        record = _read_record(args.path)
    except RecordFormatError as error:
        print(f"anchor: {args.path.as_posix()}: {error}", file=sys.stderr)
        return EXIT_INVALID
    if requested is not None and record.id != requested:
        # Pedido por id: un archivo renombrado a mano no se hace pasar por otro registro.
        print(f"anchor: {args.path.as_posix()} contains {record.id}, not {requested}", file=sys.stderr)
        return EXIT_INVALID

    if args.json:
        print(json.dumps(record.model_dump(mode="json", by_alias=True), indent=2, ensure_ascii=False))
    else:
        print(render_record(record))
    return EXIT_OK


def _path_for_id(text: str, start: Path) -> tuple[RecordId, Path] | None:
    """Un ID como `dec_01…` → `(id, archivo)` en `.anchor/records/` (o None)."""
    from anchor.store.record_store import RecordNotFoundError, RecordStore

    try:
        record_id = RecordId.parse(text)
    except InvalidIdError:
        return None
    root = find_project_root(start)
    if root is None:
        return None
    try:
        return record_id, RecordStore(root).find(record_id)
    except RecordNotFoundError:
        return None


if __name__ == "__main__":
    sys.exit(main())
