"""Cross-check the installed product implementation against the research corpus."""

import argparse
import csv
import itertools
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE.parents[1]
LAB = HERE.parent / "05-02-01-admission" / "postgres"


def cross_check(product):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    if product:
        sys.path.insert(0, str(product.resolve() / "backend" / "db_v2"))
    sys.path[1:1] = [
        str(DB / "stage-03" / "validation"),
        str(DB / "stage-03" / "tests"),
    ]
    from stage031_helpers import make_proof

    from andromeda_db2 import adm
    from andromeda_db2.adm.messages import SCHEMA

    if product:
        assert Path(adm.__file__).resolve().is_relative_to(product.resolve())
    assert SCHEMA == json.loads(
        (HERE.parent / "05-02-02-adm" / "outcome.schema.json").read_text("utf8")
    )
    fixture = json.loads(
        (DB / "stage-02" / "fixtures" / "admission_places.json").read_text("utf8")
    )
    counts = Counter()
    for case in fixture["cases"]:
        for query in case["queries"]:
            ctx = query.get("context", {})
            proof = make_proof(
                scope={
                    "campaign_ref": ctx.get("campaign_ref"),
                    "target_refs": query.get("target_ids"),
                    "as_of": ctx.get("as_of"),
                }
            )
            for evidence in (proof, None):
                result = adm.seats(
                    case["allocations"],
                    query,
                    case.get("overlaps", []),
                    proof=evidence,
                    corpus_checksum=proof["corpus_checksum"],
                    now="2026-06-02T00:00:00Z",
                )
                expected = query["expected_status"]
                if expected == "exact" and not evidence:
                    expected = "indeterminate"
                assert result["status"] == expected, (case["id"], expected, result)
                assert result["value"] == (
                    query.get("expected_value") if expected == "exact" else None
                )
            counts[query["expected_status"]] += 1
    assert sum(counts.values()) == 57 and counts["exact"] == 31
    rows = defaultdict(list)
    with (LAB / "candidate-exams.csv").open(encoding="utf-8", newline="") as stream:
        for cell in csv.DictReader(stream):
            rows[cell["page"], cell["ordinal"], cell["code"]].append(cell)
    checked = held = 0
    assert len(rows) == 82
    for cells in rows.values():
        if any(c["state"] != "candidate" for c in cells):
            held += len(cells)
            continue
        tree = [{"id": "root", "node_kind": "operator", "operator": "AND"}]
        if any(c["optional"] == "1" for c in cells):
            tree.append(
                {
                    "id": "alt",
                    "node_kind": "operator",
                    "operator": "OR",
                    "parent_node_ref": "root",
                    "ordinal": 0,
                }
            )
        for i, c in enumerate(cells, 1):
            tree.append(
                {
                    "id": c["subject"],
                    "node_kind": "exam",
                    "exam_ref": c["subject"],
                    "minimum_score": int(c["minimum"]),
                    "ordinal": i,
                    "parent_node_ref": "alt" if c["optional"] == "1" else "root",
                }
            )
        for deltas in itertools.product((None, -1, 0), repeat=len(cells)):
            marks = {
                c["subject"]: int(c["minimum"]) + d
                for c, d in zip(cells, deltas, strict=True)
                if d is not None
            }
            strict = [
                d for c, d in zip(cells, deltas, strict=True) if c["optional"] == "0"
            ]
            choices = [
                d for c, d in zip(cells, deltas, strict=True) if c["optional"] == "1"
            ]
            if -1 in strict or choices and all(d == -1 for d in choices):
                expected = "not_eligible"
            elif None in strict or choices and 0 not in choices:
                expected = "indeterminate"
            else:
                expected = "eligible"
            result = adm.evaluate_rule_set(
                {"id": "trial", "status": "published"},
                tree,
                {"exam_scores": marks},
                as_of="2026-07-01",
            )
            assert result["status"] == expected, (
                cells[0]["code"],
                marks,
                expected,
                result,
            )
            checked += 1
    assert checked == 4995 and held == 4
    print(
        json.dumps(
            {
                "queries": dict(counts),
                "with_and_without_proof": 114,
                "synthetic_scores": checked,
                "held_exam_cells": held,
                "schema_matches": True,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "product",
        type=Path,
        nargs="?",
        help="Product clone. Omit to use an installed wheel.",
    )
    cross_check(parser.parse_args().product)
