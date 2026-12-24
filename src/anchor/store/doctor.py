"""`anchor doctor`: revisión completa de los registros de un proyecto (FR-003).

Junta estas comprobaciones:
1. cada archivo: que se lea y sea un registro válido;
2. su ubicación: carpeta de la familia y nombre igual al id (también en
   mayúsculas y minúsculas, que Windows no distingue);
3. los patrones `code:` de `scope` (avisos);
4. el conjunto: reglas de `anchor.domain.integrity`;
5. el registro de eventos: archivos cuya última línea no acaba en salto,
   líneas que no se pueden leer, y señales de líneas escritas a mano (fecha
   futura, carpeta del mes o nombre de sesión que no cuadran, aceptaciones
   sin hashes o con un hash que no es de ningún contenido conocido). Esto
   detecta, no impide: quien puede escribir en `.anchor/` puede escribir
   cualquier cosa.

Solo informa: no corrige nada.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from anchor.domain.event import Event, EventKind
from anchor.domain.ids import RecordId
from anchor.domain.integrity import Issue, Severity, check_records
from anchor.domain.scope import pattern_problems
from anchor.store.event_log import EventLog
from anchor.store.record_store import LoadedFile, RecordStore


@dataclass(frozen=True)
class Finding:
    issue: Issue
    path: Path | None


@dataclass(frozen=True)
class DoctorReport:
    files: int
    valid: int
    findings: list[Finding]

    @property
    def errors(self) -> int:
        return sum(f.issue.severity is Severity.ERROR for f in self.findings)

    @property
    def warnings(self) -> int:
        return sum(f.issue.severity is Severity.WARNING for f in self.findings)


def run_doctor(root: Path, loaded: list[LoadedFile] | None = None) -> DoctorReport:
    """Revisa el proyecto. `loaded` evita leer otra vez los registros si quien
    llama ya los tiene (`recover` los lee para su informe): leerlos es casi
    todo el coste."""
    store = RecordStore(root)
    if loaded is None:
        loaded = store.load_all()
    findings: list[Finding] = []
    paths_by_id: dict[RecordId, Path] = {}

    for item in loaded:
        if item.record is None:
            code = "outside-anchor" if item.outside else "invalid-record"
            for problem in item.problems:
                findings.append(Finding(Issue(Severity.ERROR, code, problem), item.path))
            continue

        record = item.record
        paths_by_id.setdefault(record.id, item.path)
        expected = store.path_for(record)
        # Se comparan los textos: en Windows `Path` no distingue mayúsculas, y
        # `POL_….MD` en vez de `pol_….md` sería invisible.
        relative = expected.relative_to(root).as_posix()
        actual = item.path.relative_to(root).as_posix()
        if actual != relative:
            message = f"should be at {relative}"
            if actual.casefold() == relative.casefold():
                message += " (the file name's case differs from the id)"
            findings.append(Finding(Issue(Severity.ERROR, "wrong-location", message, record.id), item.path))
        for entry in record.scope:
            for problem in pattern_problems(entry):
                findings.append(Finding(Issue(Severity.WARNING, "scope-pattern", problem, record.id), item.path))

    records = [item.record for item in loaded if item.record is not None]
    for issue in check_records(records):
        path = paths_by_id.get(issue.record) if issue.record else None
        findings.append(Finding(issue, path))

    log = EventLog(root)
    for path in log.unterminated():
        message = "the last line has no newline (an unfinished write, or edited by hand); it is not read"
        findings.append(Finding(Issue(Severity.WARNING, "event-line-unterminated", message), path))
    located, bad = log.read_located()
    for line in bad:
        message = f"line {line.line} cannot be read and is ignored: {line.problem}"
        findings.append(Finding(Issue(Severity.WARNING, "event-line-invalid", message), line.path))
    current = {str(item.record.id): item.content_hash for item in loaded if item.record is not None}
    findings.extend(_event_findings(located, current))

    if store.cache_rejected == "bad-signature":
        message = (
            "the records cache was not signed with this user's key (tampered with, unpacked from an "
            "archive, or the key changed); it was ignored and rebuilt from the files"
        )
        findings.append(Finding(Issue(Severity.WARNING, "records-cache-rejected", message), store.cache_path))

    return DoctorReport(files=len(loaded), valid=len(records), findings=findings)


# Margen para relojes un poco adelantados entre máquinas.
_CLOCK_SKEW = timedelta(minutes=5)
_HASHED_KINDS = (EventKind.RECORD_ACCEPTED, EventKind.RECORD_SUPERSEDED)


def _event_findings(located: list[tuple[Path, Event]], current: dict[str, str | None]) -> list[Finding]:
    """Señales de líneas de eventos que ANCHOR no habría escrito así."""
    findings: list[Finding] = []
    # Contenidos conocidos de cada registro: el actual y el "antes" de cada
    # cambio posterior. El "después" de una aceptación tiene que ser uno de ellos.
    known: dict[str, set[str]] = {}
    for _, event in located:
        before = event.data.get("before_hash")
        if event.subject is not None and isinstance(before, str):
            known.setdefault(str(event.subject), set()).add(before)
    for record_id, digest in current.items():
        if digest:
            known.setdefault(record_id, set()).add(digest)

    limit = datetime.now(UTC) + _CLOCK_SKEW
    for path, event in located:
        def warn(code: str, message: str) -> None:
            findings.append(Finding(Issue(Severity.WARNING, code, f"{event.id}: {message}", event.subject), path))

        if event.ts > limit:
            warn("event-in-future", f"dated {event.ts.isoformat()}, in the future")
        if path.parent.name != f"{event.ts:%Y-%m}":
            warn("event-wrong-month", f"dated {event.ts:%Y-%m} but stored in {path.parent.name}/")
        if path.stem != str(event.session):
            warn("event-wrong-session", f"belongs to session {event.session} but is in {path.name}")
        if event.kind in _HASHED_KINDS and event.subject is not None:
            after = event.data.get("after_hash")
            if "before_hash" not in event.data or not isinstance(after, str):
                warn("event-hash-missing", f"{event.kind} without before_hash/after_hash (not written by ANCHOR)")
            elif str(event.subject) in current and after not in known.get(str(event.subject), set()):
                warn(
                    "event-hash-unknown",
                    f"{event.kind} of {event.subject}: after_hash matches no known content of the record "
                    "(written by hand, or the file was edited outside ANCHOR since)",
                )
    return findings
