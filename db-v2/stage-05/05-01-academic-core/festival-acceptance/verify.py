"""Verify the frozen SDK 20 regression evidence, including the independent domain."""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "sdk-acceptance"
PRODUCT = "d44e99cfb03c4ede425a62b6b58b6817c1970bb4"
RESEARCH = "4aca2ab795da6a3b7ce5a01e2d2ead223164af54"


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def evidence(directory):
    previous = PREVIOUS / "results"
    assert {p.name for p in directory.glob("*.json")} == {
        p.name for p in previous.glob("*.json")
    }
    data = {p.stem: load(p) for p in directory.glob("*.json")}
    assert len(data) == 19
    assert data["run"] == {
        **load(previous / "run.json"),
        "product": PRODUCT,
        "research": RESEARCH,
    }
    assert not data["run"]["working"] and len(set(data["run"]["jobs"])) == 27
    assert data["schema"] == {**load(previous / "schema.json"), "product": PRODUCT}
    assert data["schema"]["postgres"] == "16.12"
    for key in ("ac09", "scope", "positive", "campus", "restore", "slices"):
        assert data[key] == load(previous / f"{key}.json"), key
    assert (
        data["ac09"]["tables_reconciled"] == 66
        and data["ac09"]["terminal_replay_identical"]
    )
    assert data["checks"]["ac10"]["tests"] == ["test_ac10_upgrade"]
    tests = data["collection"]["tests"]
    assert len(tests) == len(set(tests)) == data["collection"]["count"] == 397
    old_tests = load(previous / "collection.json")["tests"]
    changes = set(tests) - set(old_tests)
    assert set(old_tests) <= set(tests) and len(changes) == 9
    assert all(t.startswith("tests/test_sdk_") for t in changes)
    assert sum(t.startswith("tests/test_sdk_") for t in tests) == 48
    shuffled = tests.copy()
    random.Random(513).shuffle(shuffled)
    orders = {
        "normal": tests,
        "repeat": tests,
        "reverse": tests[::-1],
        "shuffle": shuffled,
    }
    assert data["suites"].keys() == orders.keys()
    for name, expected in orders.items():
        assert data["suites"][name]["tests"] == expected
    checks = data["checks"]
    assert {name: r["tests"] for name, r in checks.items()} == {
        name: r["tests"] for name, r in load(previous / "checks.json").items()
    }
    assert data["import"]["counts"] == load(previous / "import.json")["counts"]
    assert data["import"]["roundtrip"] == {"checked": 1096, "errors": [], "ok": True}
    assert (
        data["import"]["complete_chain_count"]
        == data["import"]["all_receipts_assert_receipt_checked"]
        == 1459
    )
    assert (
        data["restore"]["historical_evidence_equal"]
        and data["pitr"]["verify_before_after"]
    )
    assert all(x["sha"] == PRODUCT for x in data["fleet"])
    assert [(x["orgs"], x["depth"]) for x in data["fleet"]] == [
        (1, 0),
        (2, 0),
        (5, 0),
        (10, 0),
        (20, 0),
        (30, 0),
        (30, 12),
    ]
    assert data["large"]["target_entries"] == 10479
    assert data["growth"]["growth"][-1]["kinds"] == 256
    names = [
        *tests,
        *data["positive"],
        *(test for check in checks.values() for test in check["tests"]),
    ]
    matrix = load(PREVIOUS / "matrix.json")
    assert len(matrix) == 59
    for criterion, row in matrix.items():
        row["assessment_sdk20"] = row.pop("assessment_sdk19")
        row["evidence"] = [
            s for s in row["evidence"] if s.startswith(("results/", "AC-"))
        ]
        if criterion in {
            "AC-09",
            "AC-10",
            "AC-13",
            "AC-14",
            "AC-15",
            "AC-16",
            "AC-17",
            "AC-19",
            "AC-21",
        }:
            row["evidence"] += [
                "domain.json",
                "test_festival.py",
                "results/suites.json",
            ]
            row["evidence"] = list(dict.fromkeys(row["evidence"]))
            row["selectors"] += sorted(changes)
        assert row["evidence"]
        for item in row["evidence"]:
            if item.startswith("AC-"):
                assert item in matrix
            elif item.startswith("results/"):
                assert (directory / Path(item).name).is_file()
            else:
                assert (HERE / item).is_file()
        for selector in row["selectors"]:
            assert any(selector in name for name in names), selector
    domain = load(HERE / "domain.json")
    assert domain["synthetic"] and domain["postgres"] == "16.12"
    assert domain["version"] == "0.2.0.dev20"
    assert (domain["product"], domain["research"]) == (PRODUCT, RESEARCH)
    for scenario, pairs in {
        "source": [(33, 132), (35, 140)],
        "wheel": [(33, 132), (35, 140)],
        "port": [(23, 90), (24, 95)],
        "observatory": [(16, 59), (17, 63)],
    }.items():
        result = domain[scenario]
        assert result["passed"] == (12 if scenario in ("source", "wheel") else 9)
        assert [(r["versions"], r["receipts"]) for r in result["releases"]] == pairs
        if scenario in ("source", "wheel"):
            assert [r["activations"] for r in result["releases"]] == [1, 1]
    sizes = load(HERE / "maps.json")
    assert sizes["synthetic"] and [entry["rows"] for entry in sizes["maps"]] == [
        100,
        1000,
        10000,
    ]
    for entry in sizes["maps"]:
        values = entry["size_bytes"]
        assert (
            len(values) == 6
            and values == sorted(set(values))
            and values[-1] == entry["backup_bytes"]
        )
    return matrix


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    matrix = evidence(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "results")
    assert matrix == load(HERE / "matrix.json")
    print(
        "Verified 27 jobs, 4 orders, 48 SDK cases, 4 domain runs and 59 regression links"
    )
