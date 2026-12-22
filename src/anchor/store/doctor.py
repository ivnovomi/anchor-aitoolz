"""`anchor doctor`: revisión completa de los registros de un proyecto (FR-003).

Junta tres niveles de comprobación:
1. cada archivo: que se lea y sea un registro válido;
2. su ubicación: carpeta de la familia y nombre igual al id;
3. el conjunto: reglas de `anchor.domain.integrity`.

Solo informa: no corrige nada.
"""

from dataclasses import dataclass
from pathlib import Path

from anchor.domain.ids import RecordId
from anchor.domain.integrity import Issue, Severity, check_records
from anchor.store.record_store import RecordStore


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


def run_doctor(root: Path) -> DoctorReport:
    store = RecordStore(root)
    loaded = store.load_all()
    findings: list[Finding] = []
    paths_by_id: dict[RecordId, Path] = {}

    for item in loaded:
        if item.record is None:
            for problem in item.problems:
                findings.append(Finding(Issue(Severity.ERROR, "invalid-record", problem), item.path))
            continue

        record = item.record
        paths_by_id.setdefault(record.id, item.path)
        expected = store.path_for(record)
        if item.path != expected:
            relative = expected.relative_to(root).as_posix()
            findings.append(
                Finding(Issue(Severity.ERROR, "wrong-location", f"should be at {relative}", record.id), item.path)
            )

    records = [item.record for item in loaded if item.record is not None]
    for issue in check_records(records):
        path = paths_by_id.get(issue.record) if issue.record else None
        findings.append(Finding(issue, path))

    return DoctorReport(files=len(loaded), valid=len(records), findings=findings)
