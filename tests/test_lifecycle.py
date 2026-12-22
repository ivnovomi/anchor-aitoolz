"""Pruebas de las transiciones del ciclo de vida (lógica pura)."""

from datetime import UTC, datetime

import pytest
from helpers import make_record

from anchor.domain import lifecycle
from anchor.domain.lifecycle import TransitionError
from anchor.domain.record import Status

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)


def test_accept_and_reject_proposed() -> None:
    proposed = make_record(status="proposed")

    assert lifecycle.accept(proposed, NOW).status is Status.ACTIVE
    assert lifecycle.reject(proposed, NOW).status is Status.REJECTED
    assert lifecycle.accept(proposed, NOW).updated_at == NOW


def test_archive_active() -> None:
    assert lifecycle.archive(make_record(), NOW).status is Status.ARCHIVED


@pytest.mark.parametrize(
    ("operation", "status"),
    [
        (lifecycle.accept, "active"),
        (lifecycle.accept, "rejected"),
        (lifecycle.reject, "active"),
        (lifecycle.archive, "proposed"),
        (lifecycle.archive, "archived"),
    ],
)
def test_forbidden_transitions(operation, status: str) -> None:
    with pytest.raises(TransitionError, match="cannot"):
        operation(make_record(status=status), NOW)


def test_supersede_links_both_records() -> None:
    old = make_record(n=1)
    new = make_record(n=2, status="proposed")

    old_after, new_after = lifecycle.supersede(old, new, NOW)

    assert old_after.status is Status.SUPERSEDED
    assert old_after.superseded_by == new.id
    assert old_after.valid_to == NOW
    assert new_after.status is Status.ACTIVE
    assert new_after.supersedes == [old.id]


def test_supersede_rules() -> None:
    with pytest.raises(TransitionError, match="status is proposed"):
        lifecycle.supersede(make_record(n=1, status="proposed"), make_record(n=2), NOW)
    with pytest.raises(TransitionError, match="itself"):
        lifecycle.supersede(make_record(n=1), make_record(n=1), NOW)
    with pytest.raises(TransitionError, match="type mismatch"):
        lifecycle.supersede(make_record(n=1), make_record("memory.fact", n=2), NOW)
    with pytest.raises(TransitionError, match="replacement"):
        lifecycle.supersede(make_record(n=1), make_record(n=2, status="rejected"), NOW)


def test_original_is_unchanged() -> None:
    proposed = make_record(status="proposed")

    lifecycle.accept(proposed, NOW)

    assert proposed.status is Status.PROPOSED
