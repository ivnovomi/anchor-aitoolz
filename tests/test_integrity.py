"""Pruebas de las reglas entre registros (lógica pura, sin archivos)."""

from helpers import make_id, make_record

from anchor.domain.integrity import Severity, check_records


def codes(issues: list) -> list[str]:
    return [issue.code for issue in issues]


def test_consistent_records_have_no_issues() -> None:
    old = make_record(n=1, status="superseded", superseded_by=make_id(n=2))
    new = make_record(n=2, supersedes=[make_id(n=1)])

    assert check_records([old, new]) == []


def test_duplicate_ids() -> None:
    issues = check_records([make_record(n=1), make_record(n=1, title="otro")])

    assert codes(issues) == ["duplicate-id"]
    assert issues[0].severity is Severity.ERROR


def test_broken_references() -> None:
    record = make_record(n=1, supersedes=[make_id(n=99)])

    issues = check_records([record])

    assert codes(issues) == ["broken-reference"]
    assert str(make_id(n=99)) in issues[0].message


def test_one_sided_supersession_is_a_warning() -> None:
    old = make_record(n=1, status="superseded", superseded_by=make_id(n=2))
    new = make_record(n=2)  # no dice que sustituye a old

    issues = check_records([old, new])

    assert codes(issues) == ["one-sided-supersession"]
    assert issues[0].severity is Severity.WARNING


def test_supersession_cycle_is_reported_once() -> None:
    a = make_record(n=1, status="superseded", superseded_by=make_id(n=2), supersedes=[make_id(n=3)])
    b = make_record(n=2, status="superseded", superseded_by=make_id(n=3), supersedes=[make_id(n=1)])
    c = make_record(n=3, status="superseded", superseded_by=make_id(n=1), supersedes=[make_id(n=2)])

    issues = [i for i in check_records([a, b, c]) if i.code == "supersession-cycle"]

    assert len(issues) == 1
    assert issues[0].message.count("->") == 3
