"""Ruta rápida del hook antes de editar (dec_01MAJFT4E6RE3WB3YGF93F83F1, FR-907).

`anchor-pre-edit` arranca este módulo con el Python del entorno de ANCHOR
(`python -I -m anchor.adapters.pre_edit_fast`) antes que el CLI completo.
Solo importa la biblioteca estándar y módulos puros de ANCHOR: nada de
pydantic ni PyYAML, que son la mayor parte del arranque. Lee los registros
de la caché que escribe el almacén (`.anchor/cache/records-v1.json`) y
contesta lo mismo que la ruta normal (`claude_code.pre_tool_use`), byte a
byte, y apunta el mismo evento `context.delivered` (FR-404).

Si no puede contestar con seguridad, sale con el código 3 (`FALLBACK`) sin
escribir nada, y el script usa la ruta normal. Eso pasa con cualquier duda:
caché ausente, rota o de otro código; un registro que no está en la caché,
que cambió o que cambió hace menos de 2 s; un enlace o junction en
`records/`; un módulo puro que todavía no existe; cualquier error inesperado.

Lo que decide la respuesta (qué secciones, las etiquetas, cuándo pausar, el
texto) está aquí y lo usa también la ruta normal, así que las dos no pueden
separarse. Lo único repetido es cómo `context.engine.build` elige y recorta
los registros para un archivo (`_package`); una prueba de oro compara las dos
rutas con muchos casos.
"""

import json
import math
import os
import posixpath
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from typing import Any

# "No puedo contestar rápido": el script usa la ruta normal. 75 (EX_TEMPFAIL) y
# no 3: en Windows `abort()` sale con 3, y un abort después de apuntar el
# evento haría que la ruta normal lo apuntara otra vez.
FALLBACK = 75

# Igual que `claude_code.ADDITIONAL_CONTEXT_LIMIT` (este módulo no puede importarlo).
ADDITIONAL_CONTEXT_LIMIT = 10_000
PRE_EDIT_BUDGET = 2500
PRE_EDIT_SECTIONS = {
    "constraints": "Constraint in force",
    "decisions": "Decision in force",
    "pending": "Proposal not accepted yet (not binding)",
}


class Fallback(Exception):
    """No se puede contestar por la ruta rápida: que conteste la normal."""


# --- compartido con la ruta normal ------------------------------------------------


@dataclass(frozen=True)
class Scoped:
    """Un registro cuyo ámbito cubre el archivo, tal como sale en el aviso."""

    section: str  # "constraints", "decisions" o "pending"
    id: str
    title: str
    why: str  # "applies to <patrones>"
    path: str  # el archivo del registro, relativo a la raíz
    text: str  # el cuerpo, o "" si solo cabe el título


def project_dir(payload: Mapping[str, Any], environ: Mapping[str, str]) -> Path:
    for candidate in (environ.get("CLAUDE_PROJECT_DIR"), payload.get("cwd")):
        if isinstance(candidate, str) and candidate:
            return Path(candidate)
    return Path.cwd()


def parse_payload(raw_input: str) -> dict[str, Any]:
    try:
        value = json.loads(raw_input) if raw_input.strip() else {}
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def edited_file(payload: Mapping[str, Any]) -> str | None:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    file = tool_input.get("file_path") or tool_input.get("notebook_path")
    return file if isinstance(file, str) and file else None


def inside_project(relative: str) -> str | None:
    """La ruta relativa ya sin `..` ni `.`; `None` si queda fuera del proyecto
    o dentro de `.anchor/` (los propios registros no tienen ámbito de código).

    Sin normalizar, `src/../.anchor/a.md` se colaba como archivo del proyecto.
    En Windows los nombres no distinguen mayúsculas: `.ANCHOR/` es lo mismo."""
    if Path(relative).is_absolute() or PureWindowsPath(relative).drive or relative.startswith("/"):
        return None
    clean = posixpath.normpath(relative)
    folded = clean.casefold() if os.name == "nt" else clean
    if clean in ("", ".") or clean == ".." or clean.startswith("../"):
        return None
    if folded == ".anchor" or folded.startswith(".anchor/"):
        return None
    return clean


def in_force_ids(scoped: list[Scoped]) -> list[str]:
    """Los que obligan en el papel: de ellos hay que saber quién los aceptó."""
    return [item.id for item in scoped if item.section != "pending"]


def respond(relative: str, scoped: list[Scoped], who: Mapping[str, str],
            marked: bool) -> tuple[str, dict[str, Any]]:
    """La respuesta del hook (JSON) y lo que se añade al evento de entrega.

    Las decisiones y restricciones que no aceptó un humano
    (dec_01MAJFT5ADFHBG1K1D0Y7RW3DR) se muestran marcadas y nunca pausan."""
    lines: list[str] = []
    shown: list[str] = []
    unconfirmed: list[str] = []
    binding = False
    for item in scoped:
        label = PRE_EDIT_SECTIONS[item.section]
        if item.section != "pending":
            actor = who.get(item.id)
            if actor is None or not actor.startswith("human:"):
                by = f"accepted by {actor}" if actor else "no acceptance recorded"
                label += f", NOT confirmed by the user ({by})"
                unconfirmed.append(item.id)
            else:
                binding = True
        pattern = item.why.removeprefix("applies to ")
        lines.append(f"- {label}: {item.id} \"{item.title}\" (scope {pattern}; {item.path})")
        if item.text:
            lines += [f"    {line}" if line else "" for line in item.text.splitlines()]
        shown.append(item.id)
    if unconfirmed:
        lines.append("Records marked NOT confirmed by the user were made active without a human "
                     "acceptance: ask the user before relying on them, and never accept them yourself.")
    # Pausar solo si el filtro de shell ya apuntó el archivo: así el
    # reintento pasa seguro. Sin esa marca, avisar sin pausar nunca bucle.
    pause = binding and marked
    if pause:
        text = "\n".join([
            f"ANCHOR paused this edit once, so the records that apply to {relative} are read before it is made:",
            *lines,
            "Decisions and constraints in force are binding for this file. If the change already follows them, "
            "make the same call again; if it has to go against one, ask the user first. "
            "ANCHOR checks each file once per session, so the next attempt goes through.",
        ])
        output = {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                  "permissionDecisionReason": text[:ADDITIONAL_CONTEXT_LIMIT]}
    else:
        text = "\n".join([
            f"ANCHOR: records that apply to {relative}, which is about to be changed:", *lines,
            "Decisions and constraints in force are binding for this file; "
            "changes that go against one need the user's agreement first.",
        ])
        output = {"hookEventName": "PreToolUse", "additionalContext": text[:ADDITIONAL_CONTEXT_LIMIT]}
    extra: dict[str, Any] = {"included": shown, "trigger": "pre-tool-use", "paused": pause}
    if unconfirmed:
        extra["unconfirmed"] = list(unconfirmed)
    return json.dumps({"hookSpecificOutput": output}, ensure_ascii=False), extra


# --- la ruta rápida ---------------------------------------------------------------


def _pure() -> dict[str, Any]:
    """Lo que la ruta rápida toma de módulos puros de ANCHOR: las mismas
    funciones que usa la ruta normal (`context.scope` las reexporta)."""
    try:
        from anchor.domain.scope import applies_to, is_global, normalize
        from anchor.store.project import find_project_root
    except ImportError as error:
        raise Fallback(f"pure helpers missing: {error}") from None
    return {"applies_to": applies_to, "is_global": is_global, "normalize": normalize,
            "find_project_root": find_project_root}


def _validity() -> Callable[[dict[str, Any]], bool]:
    """La comprobación sin pydantic de que la cabecera de la caché de
    registros vale para este intérprete y este código (la del almacén)."""
    from anchor.store.cache_header import validity_matches

    return validity_matches


def _actor_pattern() -> str:
    from anchor.domain.ids import ACTOR_PATTERN

    return ACTOR_PATTERN


def _append_event(root: Path, line: str, now: datetime, session: str) -> None:
    """Como `EventLog.append`: el mismo archivo, la misma escritura y el mismo
    bloqueo (`anchor.store.locking.append_line`)."""
    from anchor.store.locking import append_line

    anchor = root / ".anchor"
    path = anchor / "events" / f"{now:%Y-%m}" / f"{session}.jsonl"
    append_line(path, (line + "\n").encode("utf-8"), lock_path=anchor / "cache" / "events.lock")


@dataclass
class _Record:
    """Lo que la ruta rápida necesita de un registro (de la caché)."""

    id: str
    type: str
    status: str
    title: str
    importance: int
    scope: list[str]
    body: str


def cached_records(root: Path, trusted_header: Callable[[dict[str, Any]], bool]) -> list[_Record]:
    """Los registros de la caché, solo si están todos y al día; si no, `Fallback`.

    La caché solo vale firmada por este usuario para esta raíz
    (`cache_header.load_verified`: sin eso, un `.anchor/cache/` llegado en
    un zip podría hacer pasar por vigente lo que no lo es) y escrita por este
    mismo intérprete y código (`trusted_header`, normalmente
    `validity_matches`). Mismos archivos que `RecordStore.files()`
    (`records/**/*.md`, en el mismo orden). Cada uno tiene que estar en la
    caché con su misma firma (`file_signature`), no ser reciente (`is_racy`)
    y tener el mismo contenido (`content_matches`, el sha256 de los bytes: en
    Windows una edición del mismo tamaño con la fecha restaurada no cambia
    la firma; la ruta normal hace la misma comprobación), y la caché no puede tener entradas de más. Un enlace o
    junction hace que la ruta normal decida si está dentro de `.anchor/`:
    aquí se cede."""
    from anchor.store.cache_header import CACHE_FILE, content_matches, file_signature, is_racy, load_verified

    anchor = root / ".anchor"
    base = anchor / "records"
    header = load_verified(anchor / "cache" / CACHE_FILE, root)
    if header is None or not trusted_header(header):
        raise Fallback("no records cache signed for this root and code")
    entries = header.get("entries")
    if not isinstance(entries, dict):
        raise Fallback("bad records cache")

    now = time.time_ns()
    found: list[tuple[Path, str]] = []
    _walk(base, root, found)
    records: list[_Record] = []
    seen: set[str] = set()
    for path, rel in sorted(found):
        try:
            info = os.stat(path)  # `scandir` no trae ino/dev en Windows
        except OSError:
            raise Fallback(f"cannot stat {rel}") from None
        entry = entries.get(rel)
        if (not isinstance(entry, dict) or entry.get("stat") != file_signature(info) or is_racy(info, now)
                or not content_matches(path, entry)):
            raise Fallback(f"{rel} not in the cache or changed")
        records.append(_record(entry.get("record")))
        seen.add(rel)
    if seen != entries.keys():
        raise Fallback("cache has records that are gone")
    return records


# Como el `*.md` de `Path.rglob`: en Windows no distingue mayúsculas.
_is_md: Callable[[str], bool] = (
    (lambda name: name.lower().endswith(".md")) if os.name == "nt" else (lambda name: name.endswith(".md"))
)


def _walk(folder: Path, root: Path, found: list[tuple[Path, str]]) -> None:
    """Los `.md` bajo `folder`. Un enlace o junction, archivo o carpeta: `Fallback`."""
    try:
        entries = list(os.scandir(folder))
    except OSError:
        raise Fallback(f"cannot list {folder}") from None
    for entry in entries:
        try:
            if entry.is_symlink() or entry.is_junction():
                raise Fallback(f"{entry.path} is a link")
            if entry.is_dir(follow_symlinks=False):
                _walk(Path(entry.path), root, found)
            elif _is_md(entry.name) and entry.is_file(follow_symlinks=False):
                path = Path(entry.path)
                found.append((path, path.relative_to(root).as_posix()))
        except OSError:
            raise Fallback(f"cannot stat {entry.path}") from None


def _record(data: object) -> _Record:
    if not isinstance(data, dict):
        raise Fallback("bad cache entry")
    try:
        record = _Record(data["id"], data["type"], data["status"], data["title"], data.get("importance", 3),
                         list(data.get("scope", [])), data.get("body", ""))
    except (KeyError, TypeError):
        raise Fallback("bad cache entry") from None
    if not all(isinstance(v, str) for v in (record.id, record.type, record.status, record.title, record.body)):
        raise Fallback("bad cache entry")
    if type(record.importance) is not int or not all(isinstance(s, str) for s in record.scope):
        raise Fallback("bad cache entry")
    return record


def _cost(record: _Record, why: str, location: str, full: bool) -> int:
    """`context.engine.Item.cost`: caracteres / 4, hacia arriba, + 4."""
    text = record.body.strip() if full else ""
    return math.ceil(len(f"{record.id} {record.title} {why} {location}\n{text}") / 4) + 4


def package(records: list[_Record], relative: str, pure: Mapping[str, Any],
            budget: int = PRE_EDIT_BUDGET) -> tuple[list[Scoped], dict[str, Any]]:
    """Lo que `context.engine.build(root, files=[relative], related=False,
    budget=...)` elige, para el hook: los registros con ámbito que cubre el
    archivo y los datos de `delivery_data`. Las mismas reglas, en el mismo
    orden (ver `build` y `_fit_mandatory`); la prueba de oro lo vigila."""
    applies_to, is_global = pure["applies_to"], pure["is_global"]
    paths = [relative]
    location = {r.id: f".anchor/records/{r.type.split('.', 1)[0]}/{r.id}.md" for r in records}

    def why(record: _Record) -> str | None:
        hits = applies_to(record, paths, [])
        if hits:
            return "applies to " + ", ".join(hits)
        return "whole project" if is_global(record) else None

    def ranked(predicate: Callable[[_Record], bool]) -> list[list[Any]]:
        chosen = [(r, why(r)) for r in records if predicate(r)]
        kept = [(r, w) for r, w in chosen if w is not None]
        kept.sort(key=lambda rw: (rw[1] == "whole project", -rw[0].importance, rw[0].id))
        return [[r, w, True] for r, w in kept]  # [registro, por qué, entero]

    sections: dict[str, list[list[Any]]] = {
        "constraints": ranked(lambda r: r.type.startswith("policy.") and r.status == "active"),
        "decisions": ranked(lambda r: r.type == "memory.decision" and r.status == "active"),
    }

    def total() -> int:
        return sum(_cost(r, w, location[r.id], full) for items in sections.values() for r, w, full in items)

    everything = [item for items in sections.values() for item in items]
    for candidate in sorted(everything, key=lambda i: (i[1] != "whole project", i[0].importance)):
        if total() <= budget:
            break
        if candidate[2] and candidate[0].body.strip():
            candidate[2] = False
    remaining = budget - total()

    taken = {r.id for items in sections.values() for r, _, _ in items}
    pending: list[list[Any]] = []
    excluded: list[str] = []
    for record in sorted(records, key=lambda r: (-r.importance, r.id)):
        if record.status != "proposed" or record.id in taken or is_global(record):
            continue
        hits = applies_to(record, paths, [])
        if hits:
            reason = "applies to " + ", ".join(hits)
            cost = _cost(record, reason, location[record.id], False)
            if cost <= remaining:
                pending.append([record, reason, False])
                remaining -= cost
            else:
                excluded.append(record.id)
    sections["pending"] = pending

    scoped = [
        Scoped(name, r.id, r.title, w, location[r.id], r.body.strip() if full else "")
        for name in ("constraints", "decisions", "pending")
        for r, w, full in sections[name]
        if w.startswith("applies to")
    ]
    data = {
        "files": list(paths), "task": None, "query": None, "budget": budget, "estimated_tokens": total(),
        "included": [r.id for name in ("constraints", "decisions", "pending") for r, _, _ in sections[name]],
        "excluded": excluded,
    }
    return scoped, data


def event_line(*, actor: str, session: str, data: Mapping[str, Any], now: datetime, event_id: str) -> str:
    """La línea de `EventLog.append` para `Event.new(kind=context.delivered, …)`:
    `model_dump(mode="json", by_alias=True)` con las claves ordenadas."""
    # Pydantic escribe la hora tal cual, con su zona, y UTC como "Z".
    stamp = now.isoformat().removesuffix("+00:00") + ("Z" if now.isoformat().endswith("+00:00") else "")
    event = {"schema": "anchor.event/1", "id": event_id, "ts": stamp, "session": session, "actor": actor,
             "kind": "context.delivered", "subject": None, "data": dict(data)}
    return json.dumps(event, ensure_ascii=False, sort_keys=True)


def answer(raw_input: str, environ: Mapping[str, str], now: datetime | None = None) -> str:
    """Lo mismo que `claude_code.pre_tool_use`, o `Fallback`."""
    now = now or datetime.now(UTC)
    payload = parse_payload(raw_input)
    file = edited_file(payload)
    if file is None:
        return ""
    pure = _pure()
    root = pure["find_project_root"](project_dir(payload, environ))
    if root is None:
        return ""
    relative = inside_project(pure["normalize"](file, root))
    if relative is None:
        return ""
    trusted = _validity()
    scoped, data = package(cached_records(root, trusted), relative, pure)
    if not scoped:
        return ""
    from anchor.recovery.activations import activators_for

    in_force = in_force_ids(scoped)
    who = activators_for(root, in_force, _actor_pattern()) if in_force else {}
    result, extra = respond(relative, scoped, who, environ.get("ANCHOR_PRE_EDIT_MARKED") == "1")
    session = _event_session(environ)
    line = event_line(actor=_event_actor(environ), session=session, data=data | extra, now=now,
                      event_id=_new_id("evt"))
    try:
        _append_event(root, line, now, session)
    except Exception as error:  # noqa: BLE001 — como la ruta normal: se contesta igual
        _diagnose("could not log the context delivery", error)
    return result


def _event_actor(environ: Mapping[str, str]) -> str:
    import re

    actor = environ.get("ANCHOR_ACTOR") or ""
    return actor if re.fullmatch(_actor_pattern(), actor) else "agent:claude-code:unknown"


def _event_session(environ: Mapping[str, str]) -> str:
    from anchor.domain.ids import IdKind, RecordId

    try:
        session = RecordId.parse(environ.get("ANCHOR_SESSION", ""))
    except Exception:  # noqa: BLE001
        session = None
    if session is None or session.kind is not IdKind.SESSION:
        session = RecordId.new(IdKind.SESSION)
    return str(session)


def _new_id(kind: str) -> str:
    from anchor.domain.ids import IdKind, RecordId

    return str(RecordId.new(IdKind(kind)))  # el mismo generador que `Event.new`


def _diagnose(what: str, error: BaseException) -> None:
    try:
        detail = " ".join(str(error).split())
        sys.stderr.write(f"anchor: {what} ({type(error).__name__}: {detail})\n")
        sys.stderr.flush()
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    """stdin → stdout, como `anchor hook claude-code pre-tool-use`.

    `FALLBACK` solo si no se ha escrito nada: ni el evento ni la
    respuesta. Ese es el único código con el que el script usa la ruta normal;
    si fallara después de apuntar el evento, la normal lo apuntaría otra vez.
    `answer` solo lanza antes de escribir el evento (un fallo al escribirlo
    lo informa y sigue), así que todo lo que salga de ahí es `FALLBACK`. Un
    fallo al escribir la respuesta (stdout cerrado, o `sys.stdout` es None) ya
    no lo es: se dice en stderr y 0."""
    try:
        raw = "" if sys.stdin is None else sys.stdin.buffer.read().decode("utf-8", "replace")
        output = answer(raw, os.environ)
    except Exception:  # noqa: BLE001 — Fallback o cualquier sorpresa, antes de escribir nada
        return FALLBACK
    try:
        out = sys.stdout
        if out is None:
            raise OSError("stdout is closed")
        if output:
            out.buffer.write((output + "\n").encode("utf-8"))
        out.flush()
    except Exception as error:  # noqa: BLE001 — el evento ya está apuntado: nunca FALLBACK
        _diagnose("could not write the answer", error)
    return 0


if __name__ == "__main__":
    sys.exit(main())
