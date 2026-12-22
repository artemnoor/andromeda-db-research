"""Regression expectations suggested by the reviewer. No DB services required."""
from itertools import permutations
import pytest
from cases import (owner, root, back, alternative, envelope, delivery, x, y, uid)
from contract import check_projection, closure, terminal
from andromeda_db2.adm import outcome_items


def test_reorder_without_conflict():
    status, _, head = delivery([envelope(back, 2, 20), envelope(root, 1, 10)])
    assert status == ["pending", "applied", "applied", "duplicate"]
    assert head == [(2, "back", 0)]


def test_never_select_a_known_fork_by_retry_order():
    batches = [envelope(back, 2, 20), envelope(alternative, 2, 50), envelope(root, 1, 10)]
    states = [delivery(batches, order) for order in [(0, 1, 2), (1, 0, 2)]]
    assert states[0][2] == states[1][2]
    for _, counts, head in states:
        assert counts["quarantine"] >= 1
        assert not head or head == [(1, "first", 1)]


def test_cycle_in_pending_parts_is_not_a_gap():
    for parts in permutations([envelope(x, 2, 30), envelope(y, 3, 40)]):
        status, counts, head = delivery(parts)
        assert not head
        assert "quarantine" in status and counts["quarantine"] > 0


def test_rows_consumed_once():
    rows = [root, back]
    assert len(outcome_items(iter(rows), owner, uid(7), uid(8), {"first", "back"})) == 2


def test_closure_handles_one_pass_input():
    for order in permutations([{1, 2}, {2, 3}, {3, 4}, {5, 6}]):
        assert closure({4}, iter(order)) == {1, 2, 3, 4}


def test_missing_basis_not_verified():
    facts = [(1, 1, None, 10, 20, True, (46, 46, 46))]
    assert check_projection(facts, [(1, 1, None, 10, 20, 138)]) != "verified"


def test_person_not_boolean():
    facts = [(1, 1, 1, 10, 20, True, (46, 46, 46))]
    assert check_projection(facts, [(True, 1, 1, 10, 20, 138)]) != "verified"


def test_codes_consumed_once():
    assert terminal([root], owner, iter(["first"])) == ("ready", {"first": 1})
