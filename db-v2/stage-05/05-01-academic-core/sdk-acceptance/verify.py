"""Cross-check published evidence or an independent collect.py output for SDK 19."""

import csv
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "orbital-acceptance" / "results"
MATRIX = HERE.parent / "acceptance-03" / "sdk-18"
PRODUCT = "5aaf7c3a83eb652491db6dfe5736f902bb22b733"
RESEARCH = "0e71ee8c9f1db66438280d511a663736765402a9"


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def evidence(directory):
    assert {p.name for p in directory.glob("*.json")} == {
        p.name for p in OLD.glob("*.json")
    }
    data = {p.stem: load(p) for p in directory.glob("*.json")}
    run = data["run"]
    assert run == {**load(OLD / "run.json"), "product": PRODUCT, "research": RESEARCH}
    assert not run["working"] and len(set(run["jobs"])) == 27
    assert data["schema"] == {**load(OLD / "schema.json"), "product": PRODUCT}
    for key in ("ac09", "scope", "positive"):
        assert data[key] == load(OLD / f"{key}.json"), key
    assert (
        data["ac09"]["tables_reconciled"] == 66
        and data["ac09"]["terminal_replay_identical"]
    )
    assert data["checks"]["ac10"]["tests"] == ["test_ac10_upgrade"]
    tests = data["collection"]["tests"]
    assert len(tests) == len(set(tests)) == data["collection"]["count"] == 388
    old_tests = load(OLD / "collection.json")["tests"]
    changes = set(tests) - set(old_tests)
    assert set(old_tests) <= set(tests) and len(changes) == 39
    assert all(t.startswith("tests/test_sdk_") for t in changes)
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
        name: r["tests"] for name, r in load(OLD / "checks.json").items()
    }
    assert data["import"]["counts"] == load(OLD / "import.json")["counts"]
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
    matrix = {}
    for source, total in (("acceptance", 21), ("findings", 38)):
        with (MATRIX / f"{source}.csv").open(encoding="utf-8-sig") as file:
            rows = list(csv.DictReader(file))
        assert len(rows) == len({r["id"] for r in rows}) == total
        for row in rows:
            selectors = row["tests_sdk18"].split()
            for selector in selectors:
                assert any(selector in name for name in names), selector
            evidence_files = [
                s for s in row["evidence_sdk18"].split() if s.startswith("results/")
            ]
            if row["id"] in {"AC-09", "AC-10", "AC-14", "AC-16", "AC-17", "AC-21"}:
                evidence_files += ["domain.json", "test_seaport.py"]
            if row["id"] == "AC-21":
                evidence_files += ["extension.json", "extend.py", "verify.py"]
            if source == "findings":
                ref = row["evidence_sdk18"].split("#")[1]
                assert ref in matrix
                evidence_files = [ref]
            else:
                assert evidence_files
                for path in evidence_files:
                    if path.startswith("results/"):
                        assert (directory / Path(path).name).is_file()
                    else:
                        assert (HERE / path).is_file()
            matrix[row["id"]] = {
                "evidence": evidence_files,
                "assessment_sdk19": row["assessment_sdk18"],
                "selectors": selectors,
            }
    domain = load(HERE / "domain.json")
    assert domain["product"] == PRODUCT and domain["research"] == RESEARCH
    assert domain["version"] == "0.2.0.dev19" and domain["postgres"] == "16.12"
    assert domain["setup"] == {
        "offline_install_failed": True,
        "retry": "passed",
        "generated_tests_passed": 2,
    }
    assert domain["synthetic"] is True
    for name in ("source", "wheel", "observatory"):
        assert domain[name]["passed"] == 9
        expected = (
            [(16, 59), (17, 63)] if name == "observatory" else [(23, 90), (24, 95)]
        )
        assert [
            (r["versions"], r["receipts"]) for r in domain[name]["releases"]
        ] == expected
    extension = load(HERE / "extension.json")
    assert extension["changes"]["added"] == ["ext_package"]
    assert not any(v for k, v in extension["changes"].items() if k != "added")
    assert (
        extension["excess_rejected"] is True and extension["preview"]["rows"] == 10023
    )
    assert extension["preview"]["versions"]["ext_package@1"] == 10000
    assert sum(extension["preview"]["versions"].values()) == 10023
    assert extension["preview"]["rules"] == 8
    return matrix


def check_matrix(matrix):
    # This is a regression crosswalk. A green run cannot promote a legacy limitation.
    assert load(HERE / "matrix.json") == matrix


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    matrix = evidence(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "results")
    check_matrix(matrix)
    print(
        f"Checked 27 jobs, 4 orders, 39 new SDK cases and links for {len(matrix)} criteria and findings"
    )
