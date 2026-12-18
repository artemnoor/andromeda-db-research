"""Allowlist aggregate facts from local runs. Do not copy raw output to Git."""

import argparse
from collections import Counter
import json
from pathlib import Path
import random
import re

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent / "independent-audit-02" / "results"


def summarize(logs, dest, suites):
    dest.mkdir(exist_ok=True)

    def read(name):
        return (logs / name).read_text(encoding="utf-8-sig")

    def load(name):
        return json.loads(read(name + ".json"))

    def save(name, value):
        (dest / (name + ".json")).write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    if suites:
        runs = {}
        for order in ["normal", "repeat", "reverse", "shuffle"]:
            log = read(order + ".log")
            passed = re.findall(r"^(tests/\S+::\S+) PASSED\s+\[", log, re.M)
            assert len(set(passed)) == len(passed) == 84, (order, len(passed))
            expected = runs["normal"]["tests"].copy() if runs else passed
            if order == "reverse":
                expected.reverse()
            elif order == "shuffle":
                random.Random(513).shuffle(expected)
            assert expected == passed
            summary = re.search(r"84 passed, (\d+) warnings? in ([\d.]+)s", log)
            assert summary
            runs[order] = dict(
                tests=passed, warnings=int(summary[1]), seconds=float(summary[2])
            )
        save("suites", runs)
        return
    positive = dict(
        re.findall(
            r"::(test_\w+) (PASSED|FAILED|SKIPPED|ERROR)\s+\[", read("positive.log")
        )
    )
    assert (
        positive
        == json.loads((HERE / "compatibility.json").read_text(encoding="utf8"))[
            "positive"
        ]
    )
    save("positive", positive)
    dates = load("periods")
    assert dates["invalid_rejected"] == 105 and dates["classifications"] == 2040
    save("periods", dates)
    iv = load("inventory")
    assert (
        iv["postgres"] == "16.12" and iv["deploy"]["alembic_version"] == "0010_snapshot"
    )
    assert iv["deploy"]["schema_fingerprint_equal_clean_vs_template"]
    assert len(iv["immutable_0001_0008"]) == 20
    iv["schema_inventory"] = {
        k: v for k, v in iv["schema_inventory"].items() if isinstance(v, int)
    }
    scope = load("scope_sweep")
    summary = {
        k: iv[k]
        for k in [
            "product",
            "postgres",
            "schema_inventory",
            "deploy",
            "fingerprint",
            "immutable_0001_0008",
        ]
    }
    summary["sweep"] = dict(Counter(x for row in scope.values() for x in row.values()))
    summary["endpoints"] = len(scope)
    save("schema", summary)
    save("scope", scope)
    assert load("campus") == json.loads(
        (HERE / "campus/result.json").read_text(encoding="utf8")
    )
    assert "1 passed" in read("zone.log")
    data = load("provenance_audit")
    old = json.loads((AUDIT / "import.json").read_text(encoding="utf8"))
    data["counts"].pop("activation_id", None)
    current = {k: data[k] for k in old}
    assert current == old, [k for k in current if current[k] != old[k]]
    save(
        "import",
        dict(
            current,
            manifest_digest=data["manifest_digest"],
            bundle_digest=data["bundle_digest"],
        ),
    )
    detail = load("measured")
    assert detail["digest"] == data["manifest_digest"]
    assert detail["clean_errors"] == 0 and detail["broken_errors"] == 3
    detail["plans"] = {
        k: {
            field: v[0]["Plan"][field]
            for field in [
                "Shared Hit Blocks",
                "Temp Read Blocks",
                "Temp Written Blocks",
            ]
        }
        for k, v in detail["plans"].items()
    }
    report = dict(benchmark=load("bench"), probe=detail)
    for name in ["bounded-base", "bounded"]:
        series = [json.loads(line) for line in read(name + ".jsonl").splitlines()]
        assert [x["entries"] for x in series] == [50, 250, 750, 1479] and all(
            x["same_digest"] for x in series
        )
        report[name] = series
    save("performance", report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("logs", type=Path)
    p.add_argument("--dest", type=Path, default=HERE / "results")
    p.add_argument("--suites", action="store_true")
    args = p.parse_args()
    summarize(args.logs, args.dest, args.suites)
