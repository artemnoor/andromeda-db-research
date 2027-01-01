"""05.2.3 controls with explicit proof scope for filtered queries (RC10).

The original cross_check.py remains in the historical research tree. This
runner carries over its exam controls and all 57 seat expectations. The
positive AP-29 proof must name stage S1. The original truncated proof is an
additional negative control, as is confirmation for a different stage.
"""

import csv
import hashlib
import itertools
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE.parents[3] / "db-v2"
LAB = HERE.parent / "05-02-01-admission" / "postgres"
FIXTURE = DB / "stage-02" / "fixtures" / "admission_places.json"


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    from andromeda_db2 import adm
    from andromeda_db2.adm.messages import SCHEMA

    assert "site-packages" in Path(adm.__file__).resolve().parts
    sys.path[1:1] = [
        str(DB / "stage-03" / "validation"),
        str(DB / "stage-03" / "tests"),
    ]
    from stage031_helpers import make_proof

    assert SCHEMA == json.loads(
        (HERE.parent / "05-02-02-adm" / "outcome.schema.json").read_text("utf8")
    )
    text = FIXTURE.read_text("utf8")
    assert hashlib.sha256(text.encode()).hexdigest() == "cd950e74dd1e4f0f0054729aea32fc933128e567e134aeca90a26208b68a1fb3"
    fixture = json.loads(text)
    counts = Counter()
    disputed = {}
    for case in fixture["cases"]:
        for query in case["queries"]:
            ctx = query.get("context", {})
            scope = {
                "campaign_ref": ctx.get("campaign_ref"),
                "target_refs": query.get("target_ids"),
                "as_of": ctx.get("as_of"),
            }

            def evaluate(evidence, checksum, selected=case, request=query):
                return adm.seats(
                    selected["allocations"],
                    request,
                    selected.get("overlaps", []),
                    proof=evidence,
                    corpus_checksum=checksum,
                    now="2026-06-02T00:00:00Z",
                )

            if "stage_ref" in ctx:
                assert case["id"] == "AP-29" and ctx["stage_ref"] == "S1"
                assert not disputed
                for name, additions in (("omitted", {}), ("wrong", {"stage_ref": "S2"})):
                    old = make_proof(scope={**scope, **additions})
                    probe = evaluate(old, old["corpus_checksum"])
                    assert probe["status"] == "indeterminate" and probe["value"] is None
                    assert "completeness_proof_scope_mismatch" in probe["reasons"]
                    disputed[name] = probe["status"]
                scope["stage_ref"] = ctx["stage_ref"]
            proof = make_proof(scope=scope)
            for evidence in (proof, None):
                result = evaluate(evidence, proof["corpus_checksum"])
                expected = query["expected_status"]
                if expected == "exact" and not evidence:
                    expected = "indeterminate"
                assert result["status"] == expected, (case["id"], expected, result)
                assert result["value"] == (
                    query.get("expected_value") if expected == "exact" else None
                )
            counts[query["expected_status"]] += 1
    assert len(disputed) == 2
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
                "ap29_negative": disputed,
                "with_and_without_proof": 114,
                "synthetic_scores": checked,
                "held_exam_cells": held,
                "schema_matches": True,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
