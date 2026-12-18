"""Validate complete runs. Export only deterministic identifiers and safe aggregates."""

import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "evolution-03"
INPUT = Path(sys.argv[1])
OUT = HERE / "results"
OUT.mkdir(exist_ok=True)


def read(name):
    return (INPUT / name).read_text(encoding="utf-8-sig")


def load(name):
    assert not read("verified-" + name + ".err").strip()
    return json.loads(read("verified-" + name + ".out"))


def save(name, value):
    (OUT / (name + ".json")).write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def suites(prefix, total):
    runs = {}
    for order in ["normal", "reverse", "shuffle", "repeat"]:
        log = read(prefix + "-" + order + ".log")
        passed = re.findall(r"^(tests/\S+) PASSED\s+\[", log, re.MULTILINE)
        assert len(set(passed)) == len(passed) == total, (order, len(passed))
        expected = runs["normal"]["tests"].copy() if runs else passed
        if order == "reverse":
            expected.reverse()
        elif order == "shuffle":
            random.Random(513).shuffle(expected)
        assert expected == passed
        summary = re.search(rf"{total} passed in ([\d.]+)s", log)
        assert summary, order
        runs[order] = {"tests": passed, "seconds": float(summary[1])}
    return runs


def inventory():
    inv = load("inventory")
    assert inv["postgres"] == "16.12"
    assert inv["deploy"]["alembic_version"] == "0011_hardening"
    assert len(inv["immutable_0001_0010"]) == 30
    assert all(f.startswith("backend/db_v2/") for f in inv["changed"])
    safe = {
        k: inv[k]
        for k in (
            "product",
            "base",
            "deploy",
            "fingerprint",
            "immutable_0001_0010",
            "schema_inventory",
            "postgres",
        )
    }
    scope = load("scope")
    roles = [role for row in scope.values() for role in row.values()]
    results = Counter(v for role in roles for v in role.values())
    assert set(results) == {"42501", "28000", "deny_decision", "epoch_metadata"}
    assert scope["prv.resolve_legacy_claim"]["reviewer"]["foreign"] == "42501"
    safe.update(endpoints=len(scope), role_pairs=len(roles), outcomes=results)
    save("schema", safe)
    save("scope", scope)


def scale():
    expected = json.loads((OLD / "fleet.json").read_text(encoding="utf-8"))["after"]
    assert not read("verified-fleet.err").strip()
    rows = [json.loads(s) for s in read("verified-fleet.out").splitlines() if s]
    assert len(rows) == len(expected)
    product = load("inventory")["product"]
    for row, old in zip(rows, expected, strict=True):
        assert row["sha"] == product
        for key in (
            "orgs",
            "depth",
            "entries",
            "first_entries",
            "versions",
            "programs",
            "sources",
            "receipts",
            "issues",
        ):
            assert row[key] == old[key], (key, row[key], old[key])
    save("fleet", rows)
    large = load("large")
    assert large["server_version"] == "16.12"
    for n in (1479, 3479, 10479):
        assert large["validations"][str(n)] == {
            "coverage_kind": "full",
            "entry_count": n,
            "status": "passed",
        }
    save("large", large)


def labs():
    for name in (
        "verified-delivery.log",
        "verified-slices.log",
    ):
        assert "1 passed in" in read(name), name
    assert "2 passed in" in read("reviewed-upgrade.log")
    slices = json.loads(read("slices.json"))
    assert [slices[k]["entries"] for k in ("itmo", "urfu")] == [6, 7]
    save("slices", slices)
    pitr = load("pitr")
    assert pitr["verify_before_after"] and pitr["marker_at_target"] == 0
    assert (
        pitr["promoted_writable"] and pitr["digest_equal"] and pitr["backup_verified"]
    )
    save("pitr", pitr)
    campus = load("campus")
    assert campus == json.loads(
        (OLD / "campus/result.json").read_text(encoding="utf-8")
    )
    save("campus", campus)
    expected = json.loads((OLD / "results/import.json").read_text(encoding="utf-8"))
    actual = load("import")
    actual["counts"].pop("activation_id", None)
    assert all(actual[k] == v for k, v in expected.items())
    data = load("bench")
    assert data["digest"] == expected["manifest_digest"]
    assert data["basis"]["unclassified"] == 0
    assert data["basis"]["row_fields"] == sum(
        sum(d.values())
        for d in expected[
            "non_null_canonical_fields_without_predicate_receipt"
        ].values()
    )
    expected["evidence"] = {k: v for k, v in data["basis"].items() if k != "bindings"}
    save("import", expected)
    metrics = {
        k: data[k]
        for k in (
            "schema",
            "digest",
            "postgres",
            "median_ms",
            "paired_ms",
            "basis_ms",
            "database_bytes",
            "wal_bytes_import_publish",
            "import_seconds",
            "structural_rows",
        )
    }
    metrics["shared_hits"] = {
        k: v[0]["Plan"]["Shared Hit Blocks"] for k, v in data["plans"].items()
    }
    save("benchmark", metrics)


if __name__ == "__main__":
    assert __debug__
    inventory()
    labs()
    scale()
    positive = dict(
        re.findall(
            r"::(test_\w+) (PASSED|FAILED|SKIPPED|ERROR)\s+\[",
            read("verified-positive.log"),
        )
    )
    assert (
        positive
        == json.loads((OLD / "compatibility.json").read_text(encoding="utf-8"))[
            "positive"
        ]
    )
    save("positive", positive)
    save("suites", suites("verified", 96))


def sequential():
    # Optional second pass without simultaneous suite processes.
    folder = Path(sys.argv[2])
    old = json.loads((OLD / "results/paired.json").read_text(encoding="utf-8"))["new"]
    assert old["product"] == load("inventory")["base"]

    def result(name):
        prefix = folder / ("verified-" + name)
        assert not prefix.with_suffix(".err").read_text(encoding="utf-8-sig").strip()
        return json.loads(prefix.with_suffix(".out").read_text(encoding="utf-8-sig"))

    current = result("bench")
    large = result("large")
    assert current["schema"] == "0011_hardening"
    assert current["digest"] == old["probe"]["digest"] == load("bench")["digest"]
    assert current["structural_rows"] == old["probe"]["structural_rows"]
    assert (
        large["validations"]
        == old["benchmark"]["validations"]
        == load("large")["validations"]
    )
    summary = {}
    for version, probe, full in (
        (old["product"], old["probe"], old["benchmark"]),
        (load("inventory")["product"], current, large),
    ):
        summary[version] = {
            k: probe[k]
            for k in (
                "schema",
                "median_ms",
                "import_seconds",
                "digest",
                "database_bytes",
                "wal_bytes_import_publish",
            )
        }
        summary[version]["timings_s"] = full["timings_s"]
    summary["paired_ms"] = current["paired_ms"]
    summary["basis_ms"] = current["basis_ms"]
    save("sequential", summary)


if __name__ == "__main__" and len(sys.argv) > 2:
    sequential()
