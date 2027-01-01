"""Synthetic SDK-only checks. No connection or service required."""

import hashlib
import inspect
import json
import sys
from datetime import date
from importlib.metadata import version

from andromeda_db2.adm import details
from andromeda_db2.adm.details import evaluate_requirements
from andromeda_db2.adm.reference import requirement_engine

rule = {
    "id": "R",
    "version_label": "1",
    "status": "published",
    "root_node_ref": "X",
    "valid_from": "2026-01-01",
    "valid_to": "2027-01-01",
}
exam = {
    "id": "X",
    "node_kind": "exam",
    "exam_ref": "E",
    "ordinal": 1,
    "minimum_score": 46,
    "rule_set_ref": "R",
}
fact = {
    "id": "F",
    "subject_ref": "A",
    "rule_set_ref": "R",
    "version_label": "1",
    "condition_node_ref": "X",
    "fact_status": "met",
}


def call(node, r=rule):
    return evaluate_requirements(
        r, [node], [fact], subject_ref="A", as_of=date(2026, 1, 1)
    )


def tree():
    root = {
        "id": "X",
        "node_kind": "operator",
        "operator": "AND",
        "rule_set_ref": "R",
        "ordinal": 1,
    }
    leaves = [
        exam | {"id": k, "parent_node_ref": "X", "exam_ref": k, "ordinal": i}
        for i, k in enumerate(("A", "B"), 1)
    ]
    facts = [fact | {"condition_node_ref": k, "id": "F" + k} for k in ("A", "B")]
    results = {}
    for label, omit, change in (
        ("control", set(), {}),
        ("missing_both", {"A", "B"}, {}),
        ("missing_one", {"B"}, {}),
        ("invalid_group", set(), {"choice_group": 42}),
    ):
        children = [dict(leaf) for leaf in leaves]
        for child in children:
            if child["id"] in omit:
                del child["ordinal"]
        children[0].update(change)
        try:
            output = evaluate_requirements(
                rule, [root, *children], facts, subject_ref="A", as_of=date(2026, 1, 1)
            )
            results[label] = {
                "status": output["status"],
                "trace": [t["node"] for t in output["trace"] if "node" in t],
            }
        except ValueError:
            results[label] = {"status": "rejected"}
    return results


def run():
    cases = {
        "blank_exam": ({"exam_ref": "  "}, {}),
        "boolean_minimum": ({"minimum_score": False}, {}),
        "text_minimum": ({"minimum_score": "bad"}, {}),
        "boolean_position": ({"ordinal": False}, {}),
        "negative_position": ({"ordinal": -1}, {}),
        "conflicting_period": (
            {},
            {"valid_period": {"valid_from": "1999-01-01", "valid_to": "2000-01-01"}},
        ),
    }
    result = {}
    for key, (node, fields) in cases.items():
        try:
            status = call(exam | node, rule | fields)["status"]
        except ValueError:
            status = "rejected"
        result[key] = status
    return {
        "sdk": version("andromeda-db2"),
        "sources": {
            m.__name__: hashlib.sha256(inspect.getsource(m).encode()).hexdigest()
            for m in (details, requirement_engine)
        },
        "control": call(exam)["status"],
        "cases": result,
        "status": "PASS"
        if call(exam)["status"] == "eligible"
        and set(result.values()) <= {"rejected", "indeterminate"}
        else "FAIL",
    }


if __name__ == "__main__":
    report = run()
    if "--tree" in sys.argv:
        report["cases"] = tree()
        report["status"] = (
            "PASS"
            if all(
                item["status"]
                in ({"eligible"} if key == "control" else {"rejected", "indeterminate"})
                for key, item in report["cases"].items()
            )
            else "FAIL"
        )
    print(json.dumps(report, indent=2, sort_keys=True))
    raise SystemExit(report["status"] != "PASS")
