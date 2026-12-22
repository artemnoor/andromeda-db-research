from itertools import permutations

import pytest
from contract import check_projection, closure, terminal
from test_contract import ORG, notice


def test_single_pass_dependencies_at_both_levels():
    for order in permutations([(1, 2), (2, 3), (3, 4), (5, 6)]):
        assert closure(iter([4]), (iter(group) for group in order)) == {1, 2, 3, 4}


def test_single_pass_terminal_manifest_includes_all_codes():
    first = notice("first")
    last = notice("last", "first", "withdrawal")
    for rows in permutations([first, last]):
        assert terminal(iter(rows), ORG, iter(["first", "last"])) == (
            "ready",
            {"last": last["seats"]},
        )
        assert terminal(iter(rows[:1]), ORG, iter(["first", "last"])) == ("pending", {})


FACT = (1, 1, 1, 10, 20, True, (46, 46, 46))
ROW = (1, 1, 1, 10, 20, 138)


@pytest.mark.parametrize("index", range(5))
@pytest.mark.parametrize("invalid", [None, True, 1.0, "1"])
def test_projection_requires_typed_identity_basis_and_resources(index, invalid):
    bad_fact = (*FACT[:index], invalid, *FACT[index + 1 :])
    bad_row = (*ROW[:index], invalid, *ROW[index + 1 :])
    assert check_projection([bad_fact], [bad_row]) == "input_gap"
    assert check_projection([FACT], [bad_row]) == "projection_mismatch"


def test_projection_keeps_unknown_exclusion_and_multiplicity():
    assert check_projection([FACT], [list(ROW)]) == "verified"
    assert check_projection([FACT], [ROW, ROW]) == "projection_mismatch"
    assert check_projection([FACT, FACT], [ROW, ROW]) == "scope_conflict"
    assert check_projection([FACT], [(*ROW[:5], 138.0)]) == "projection_mismatch"
    assert check_projection([FACT], [ROW[:-1]]) == "projection_mismatch"
    assert check_projection([FACT[:-1]], []) == "input_gap"
    assert check_projection([(*FACT[:6], None)], []) == "input_gap"
    assert check_projection([(*FACT[:3], None, None, False, None)], []) == "verified"
    assert (
        check_projection([(*FACT[:3], None, None, True, (45, 99, 99))], [])
        == "verified"
    )
