"""Check the self-review bundle against the pinned checkout and recorded results."""

from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import random
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
HEAD = "b66b6b69f4e9d73db89c6b7ddc5efdd67da537f0"
BASE = "ebcd50f4ff25bb145d6c88aa6d04bd8ce4b4cfc5"
OLD = "ed6f126e6eae840248b036248fdeb2c7ae3a00e3"


def git(root, *args):
    return subprocess.check_output(
        ["git", "-C", str(root), *args], encoding="utf8"
    ).strip()


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8-sig"))


def check(product):
    assert git(product, "rev-parse", "HEAD") == HEAD
    assert not git(product, "status", "--porcelain")
    files = git(product, "diff", "--name-only", BASE, HEAD).splitlines()
    assert len(files) == 27 and all(p.startswith("backend/db_v2/") for p in files)
    git(product, "diff", "--check", BASE, HEAD)
    for audit in ["independent-audit-02", "re-audit", "remediation-02"]:
        assert not git(HERE, "diff", OLD, "--", str(HERE.parent / audit))
    for f in HERE.rglob("*.py"):
        compile(f.read_text(encoding="utf-8-sig"), str(f), "exec")
    for f in HERE.rglob("*.json"):
        json.loads(f.read_text(encoding="utf-8-sig"))
    for f in HERE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)", f.read_text(encoding="utf-8-sig")):
            if link.startswith("https://github.com/artemnoor/andromeda/"):
                if "/commit/" in link:
                    assert link.endswith(BASE)
                elif "/tree/codex/stage-05-1-3/" in link:
                    assert (product / link.split("/stage-05-1-3/")[1]).exists()
                else:
                    sha, path = link.split("/", 7)[6:]
                    assert sha == HEAD and (product / path).exists(), link
            elif not link.startswith(("https://", "#")):
                assert (f.parent / link.split("#")[0]).exists(), (f.name, link)
    schema = load("results/schema.json")
    assert schema["product"] == HEAD and schema["postgres"] == "16.12"
    assert len(schema["immutable_0001_0008"]) == 20
    for p, digest in schema["immutable_0001_0008"].items():
        assert (
            git(product, "rev-parse", BASE + ":" + p)
            == git(product, "rev-parse", HEAD + ":" + p)
            == digest
        )
    assert (
        schema["schema_inventory"]["tables"]
        == schema["schema_inventory"]["rls_enabled_tables"]
        == 80
    )
    assert schema["endpoints"] == len(load("results/scope.json")) == 87
    assert sum(schema["sweep"].values()) == 133
    suites = load("results/suites.json")
    tests = suites["normal"]["tests"]
    assert len(set(tests)) == len(tests) == 84 and suites["repeat"]["tests"] == tests
    assert suites["reverse"]["tests"] == list(reversed(tests))
    shuffled = tests.copy()
    random.Random(513).shuffle(shuffled)
    assert suites["shuffle"]["tests"] == shuffled
    positive = load("results/positive.json")
    assert len(positive) == 21 and set(positive.values()) == {"PASSED"}
    assert positive == load("compatibility.json")["positive"]
    names = list(positive) + [t.split("::")[-1] for t in tests]
    for name, n in [("acceptance", 21), ("findings", 38)]:
        with (HERE / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == len({r["id"] for r in rows}) == n
        for row in rows:
            assert None not in row and None not in row.values()
            for word in row["evidence"].split():
                if word.startswith("test_"):
                    assert any(t.startswith(word) for t in names), word
                else:
                    assert (HERE / word).is_file(), word
        if name == "acceptance":
            assert Counter(row["self_0513"] for row in rows) == dict(PASS=15, PARTIAL=6)
    dates = load("results/periods.json")
    assert dates["classifications"] == 2040 and dates["invalid_rejected"] == 105
    assert dates["default_and_explicit_day_checks"] == 60
    assert load("results-dev/baseline.json")["boundaries"] == load(
        "../independent-audit-02/results/overlay.json"
    )
    imp = load("results/import.json")
    for k, v in load("../independent-audit-02/results/import.json").items():
        assert imp[k] == v, k
    assert (
        imp["manifest_digest"] == load("compatibility.json")["digests"]["UTC"]["digest"]
    )
    perf = load("results/performance.json")
    assert perf["probe"]["digest"] == imp["manifest_digest"]
    assert perf["probe"]["clean_errors"] == 0 and perf["probe"]["broken_errors"] == 3
    assert all(
        x["same_digest"] for key in ["bounded", "bounded-base"] for x in perf[key]
    )
    for n in [1479, 3479, 10479]:
        validation = perf["benchmark"]["validations"][str(n)]
        assert validation["status"] == "passed" and validation["entry_count"] == n
    closure = load("results/cardinality.json")
    body = (
        (product / "backend/db_v2/andromeda_db2/sql/0010_manifest.sql")
        .read_text(encoding="utf8")
        .split("AS $$")[1]
        .split("$$;")[0]
        .strip()
    )
    assert (
        closure["edge_rows"] == 4
        and closure["deployed_manifest_sha256"]
        == hashlib.sha256(body.encode("utf8")).hexdigest()
    )
    assert closure["equal_missing_errors"] >= 9000
    assert load("results/paired.json")["new"]["product"] == HEAD
    assert load("results/cost.json")["validations"]["10479"]["status"] == "passed"
    fleet = load("fleet.json")
    assert len(fleet["after"]) == 7
    for a, b in zip(fleet["before"], fleet["after"], strict=True):
        assert a["sha"] == BASE and b["sha"] == HEAD
        for key in [
            "orgs",
            "depth",
            "entries",
            "issues",
            "receipts",
            "programs",
            "sources",
            "versions",
        ]:
            assert a[key] == b[key]
    assert load("campus/result.json")["verified"] == 3
    print("OK", HEAD, "84 x 4, 21 regressions, 21 criteria, 38 findings, 7 cohorts")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    check(Path(sys.argv[1]).resolve())
