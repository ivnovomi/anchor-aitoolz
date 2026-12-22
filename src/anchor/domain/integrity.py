"""Reglas que afectan a varios registros a la vez (parte de FR-003).

Cada registro por separado ya lo valida `Record`. Aquí se comprueba el
conjunto: IDs repetidos, referencias a registros que no existen, cadenas de
sustitución incoherentes y ciclos. Es lógica pura: recibe registros y
devuelve problemas, sin leer archivos.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from anchor.domain.ids import RecordId
from anchor.domain.record import Record


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class Issue:
    severity: Severity
    code: str
    message: str
    record: RecordId | None = None


def check_records(records: Sequence[Record]) -> list[Issue]:
    issues = _duplicates(records)
    by_id = {record.id: record for record in records}
    issues += _broken_references(records, by_id)
    issues += _one_sided_supersession(records, by_id)
    issues += _supersession_cycles(by_id)
    return issues


def _duplicates(records: Sequence[Record]) -> list[Issue]:
    counts = Counter(record.id for record in records)
    return [
        Issue(Severity.ERROR, "duplicate-id", f"{count} records share this id", record_id)
        for record_id, count in sorted(counts.items())
        if count > 1
    ]


def _broken_references(records: Sequence[Record], by_id: dict[RecordId, Record]) -> list[Issue]:
    issues = []
    for record in records:
        targets = [("supersedes", target) for target in record.supersedes]
        if record.superseded_by is not None:
            targets.append(("superseded_by", record.superseded_by))
        for field_name, target in targets:
            if target not in by_id:
                issues.append(
                    Issue(Severity.ERROR, "broken-reference", f"{field_name} points to missing {target}", record.id)
                )
    return issues


def _one_sided_supersession(records: Sequence[Record], by_id: dict[RecordId, Record]) -> list[Issue]:
    """A dice que B la sustituye, pero B no dice que sustituye a A (o al revés)."""
    issues = []
    for record in records:
        newer = by_id.get(record.superseded_by) if record.superseded_by else None
        if newer is not None and record.id not in newer.supersedes:
            issues.append(
                Issue(
                    Severity.WARNING,
                    "one-sided-supersession",
                    f"superseded_by {newer.id}, but {newer.id} does not list it in supersedes",
                    record.id,
                )
            )
        for older_id in record.supersedes:
            older = by_id.get(older_id)
            if older is not None and older.superseded_by != record.id:
                issues.append(
                    Issue(
                        Severity.WARNING,
                        "one-sided-supersession",
                        f"supersedes {older_id}, but {older_id} is not superseded_by it",
                        record.id,
                    )
                )
    return issues


def _supersession_cycles(by_id: dict[RecordId, Record]) -> list[Issue]:
    """Sigue cada cadena `superseded_by`; si vuelve a un registro ya visto, hay ciclo."""
    issues = []
    reported: set[RecordId] = set()
    for start in sorted(by_id):
        chain: list[RecordId] = []
        current: RecordId | None = start
        while current is not None and current in by_id and current not in chain:
            chain.append(current)
            current = by_id[current].superseded_by
        if current is not None and current in chain:
            cycle = chain[chain.index(current) :]
            if not reported.intersection(cycle):
                reported.update(cycle)
                path = " -> ".join(str(item) for item in [*cycle, current])
                issues.append(Issue(Severity.ERROR, "supersession-cycle", f"cycle: {path}", cycle[0]))
    return issues
