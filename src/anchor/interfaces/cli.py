"""Punto de entrada del comando `anchor`.

Comandos:
    anchor --version
    anchor check RUTA... [--json]   valida archivos de registro o carpetas
    anchor show ARCHIVO [--json]    muestra un registro
    anchor fmt RUTA... [--check]    reescribe registros en su forma canónica

Códigos de salida: 0 todo bien, 1 hay registros inválidos (o sin formatear
con --check), 2 mal uso.
"""

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from anchor import __version__
from anchor.domain.record import Record
from anchor.store.files import write_text_atomic
from anchor.store.records import RecordFormatError, dump_record, parse_record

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
    return args.handler(args)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="anchor", description="ANCHOR: continuidad de proyectos.")
    parser.add_argument("--version", action="version", version=f"anchor {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    check = commands.add_parser("check", help="validate record files or folders")
    check.add_argument("paths", nargs="+", type=Path, metavar="PATH")
    check.add_argument("--json", action="store_true", help="machine-readable output")
    check.set_defaults(handler=_cmd_check)

    show = commands.add_parser("show", help="show one record")
    show.add_argument("path", type=Path, metavar="FILE")
    show.add_argument("--json", action="store_true", help="machine-readable output")
    show.set_defaults(handler=_cmd_show)

    fmt = commands.add_parser("fmt", help="rewrite records in canonical form")
    fmt.add_argument("paths", nargs="+", type=Path, metavar="PATH")
    fmt.add_argument("--check", action="store_true", help="only report, do not write")
    fmt.set_defaults(handler=_cmd_fmt)

    return parser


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
    return parse_record(_read_text(path))


def _read_text(path: Path) -> str:
    try:
        with path.open(encoding="utf-8", newline="") as file:  # sin traducir \r\n
            return file.read()
    except UnicodeDecodeError:
        raise RecordFormatError(["file is not valid UTF-8"]) from None
    except OSError as error:
        raise RecordFormatError([f"cannot read file: {error.strerror}"]) from None


# --- fmt ---------------------------------------------------------------------


def _cmd_fmt(args: argparse.Namespace) -> int:
    files = _collect_files(args.paths)
    if files is None:
        return EXIT_USAGE

    changed = failed = 0
    for path in files:
        try:
            original = _read_text(path)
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
    try:
        record = _read_record(args.path)
    except RecordFormatError as error:
        print(f"anchor: {args.path.as_posix()}: {error}", file=sys.stderr)
        return EXIT_INVALID

    if args.json:
        print(json.dumps(record.model_dump(mode="json", by_alias=True), indent=2, ensure_ascii=False))
    else:
        print(_render(record))
    return EXIT_OK


def _render(record: Record) -> str:
    """Vista legible de un registro, pensada para una terminal."""
    fields = [
        ("type", record.type),
        ("status", f"{record.status} / {record.verification}"),
        ("importance", f"{record.importance}/5"),
        ("confidence", f"{record.confidence:g}"),
        ("category", record.category or "-"),
        ("actor", record.provenance.actor),
        ("source", record.provenance.source or "-"),
        ("created", f"{record.created_at:%Y-%m-%d %H:%M %Z}"),
        ("updated", f"{record.updated_at:%Y-%m-%d %H:%M %Z}"),
        ("scope", ", ".join(record.scope) or "-"),
        ("links", ", ".join(f"{link.type} -> {link.target}" for link in record.links) or "-"),
    ]
    width = max(len(name) for name, _ in fields)
    lines = [str(record.id), record.title, ""]
    lines += [f"  {name.ljust(width)}  {value}" for name, value in fields]
    if record.body.strip():
        lines += ["", "-" * 60, record.body.rstrip()]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
