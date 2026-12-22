"""Run separately from the historical Stage 02 / 03 suites."""

import csv
import json
import re
import sys
from hashlib import sha256
from itertools import permutations
from pathlib import Path

import pytest
import tomllib
from contract import (
    SCHEMA,
    check_projection,
    checksum,
    closure,
    field_heads,
    terminal,
    validate_event,
)

HERE = Path(__file__).resolve().parent
LAB = HERE.parent / "05-02-01-admission" / "postgres"
MODEL = HERE.parents[1] / "stage-03"
sys.path.extend([str(MODEL / "validation"), str(MODEL / "tests")])
import logical_guards as guards
from stage031_helpers import make_exact_v3, make_proof

PINS = {
    "logical-entities": (
        17,
        "f4fe8cfe0b085d34e53990dda0b69737c0e96552d40fa147f4d18fc8ff7cb640",
    ),
    "logical-attributes": (
        240,
        "f0a6c519c662204a557b0d01e422a76e2f0c48a2878530d9585b730de8d98a0d",
    ),
    "logical-relationships": (
        55,
        "9b8af6d06c0b7b23a02ab70d85da81ba1daaa8b5daa5efd0615628916c21e886",
    ),
    "invariant-enforcement": (
        7,
        "509f764ef454d80f5c61ce65d9492e86ad5a7e0858cc0418e5cb02c17ae4ecdc",
    ),
}


@pytest.mark.parametrize("name", PINS)
def test_inherited_model(name):
    with (MODEL / (name + ".csv")).open(encoding="utf-8-sig", newline="") as src:
        rows = [
            r
            for r in csv.DictReader(src)
            if any(
                r.get(k, "").startswith(("adm.", "INV-ADM-"))
                for k in (
                    "logical_id",
                    "target_logical_id",
                    "source_logical_id",
                    "invariant_id",
                )
            )
        ]
    assert (
        len(rows),
        sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
    ) == PINS[name]
    if name == "logical-entities":
        mapped = re.findall(
            r"^\| (ADM-\d+) \| (\w+) \|",
            (HERE / "model.md").read_text("utf8"),
            re.MULTILINE,
        )
        assert sorted(mapped) == sorted(
            (r["conceptual_entities"], r["logical_id"][4:]) for r in rows
        )


def test_pinned_sources():
    report = json.loads((LAB / "source-results.json").read_text("utf8"))
    path = LAB / "candidate-exams.csv"
    assert sha256(path.read_bytes()).hexdigest() == report["projection"]
    with path.open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f))
    keys = [(r["page"], r["ordinal"], r["code"], r["subject"]) for r in rows]
    assert len(set(keys)) == len(rows) == 291 and len({k[:3] for k in keys}) == 82
    assert {r["state"] for r in rows} == {"candidate", "review"}
    held = [r["code"] for r in rows if r["state"] == "review"]
    assert held == ["40.05.03/40.05.01"] * 4
    for code in ("12.05.01", "24.05.01", "24.05.04"):
        assert [
            (r["minimum"], r["priority"], r["optional"])
            for r in rows
            if r["code"] == code and r["subject"] == "physics"
        ] == [("46", "1", "0")]
    assert (
        report["cross_scope_links_held"],
        report["target_links_held"],
        report["dates_held"],
    ) == (79, 128, 37)
    assert (report["total"], report["unknown"], report["zero"]) == (None, 50, 32)


def test_exact_v3():
    guards.validate_seat_aggregate_result(make_exact_v3(), now="2026-06-02T00:00:00Z")
    with pytest.raises(guards.GuardError):
        guards.validate_seat_query({"query_targets": ["P"]})
    for status in (
        "partial",
        "unknown",
        "contradictory",
        "expired",
        "superseded",
        "not_applicable",
    ):
        with pytest.raises(guards.GuardError):
            guards.validate_seat_aggregate_result(
                make_exact_v3(make_proof(proof_status=status)),
                now="2026-06-02T00:00:00Z",
            )
    for patch in (
        {"query_targets": ["elsewhere"]},
        {"corpus_checksum": "0" * 64},
        {"missing_targets": ["P2"]},
        {"coverage_completeness": "partial"},
    ):
        with pytest.raises(guards.GuardError):
            guards.validate_seat_aggregate_result(
                make_exact_v3(**patch), now="2026-06-02T00:00:00Z"
            )


def test_group():
    edges = [{1, 2}, {2, 3}, {3, 4}, {5, 6}]
    for order in permutations(edges):
        assert closure({4}, order) == {1, 2, 3, 4}


def test_projection():
    facts = [
        (1, 1, 1, 10, 20, True, (46, 46, 46)),
        (1, 1, 2, 10, 21, True, (46, 46, 46)),
        (2, 1, 1, 10, 22, True, (45, 99, 99)),
        (3, 1, 1, 10, 23, False, (99, 99, 99)),
    ]
    a, b = (1, 1, 1, 10, 20, 138), (1, 1, 2, 10, 21, 138)
    assert check_projection(facts, [b, a]) == "verified"
    for plan in ([a], [b, b], [a, b, b], [a, b, (2, 1, 1, 10, 22, 243)]):
        assert check_projection(facts, plan) == "projection_mismatch"
    for i in range(len(b)):
        assert (
            check_projection(facts, [a, b[:i] + (999,) + b[i + 1 :]])
            == "projection_mismatch"
        )
    assert check_projection([facts[0][:-1] + ((46, 46, None),)], []) == "input_gap"
    assert check_projection(facts + facts[:1], [a, b]) == "scope_conflict"


def test_causality():
    a = ("a", "x", 1, [], True, False)
    b = ("b", "y", 1, [], False, False)
    c = ("c", "z", 1, ["a", "b"], False, True)
    for order in permutations([a, b, c]):
        assert field_heads(order) == "ready"
    assert field_heads([a, b]) == "dispute"
    assert field_heads([a, b, (*c[:-1], False)]) == "denied"
    assert field_heads([a, c]) == "input_gap"
    assert field_heads([a, ("a", "m", 1, [], True, False)]) == "ready"
    assert field_heads([a, ("a", "m", 1, [], False, False)]) == "conflict"
    assert (
        field_heads(
            [("a", "x", 1, ["b"], True, False), ("b", "y", 1, ["a"], False, False)]
        )
        == "cycle"
    )


ORG = "00000000-0000-4000-8000-000000000001"


def notice(code, parent="root", kind="initial", n=1):
    row = {
        "release_code": code,
        "seats": n,
        "predecessor": parent,
        "operation": kind,
        "university": ORG,
    }
    return dict(row, checksum=checksum(row))


def test_sdk_shape():
    sdk = tomllib.loads((LAB / "outcome.toml").read_text("utf8"))
    assert (sdk["kind"], sdk["version"], sdk["channel"]) == (
        "ext_adm_outcome",
        1,
        "admission",
    )
    assert set(sdk["fields"]) == set(SCHEMA["required"]) == set(SCHEMA["properties"])
    assert sdk["fields"]["university"] == {
        "type": "reference",
        "target": "organization",
        "evidence": "row",
    }
    assert sdk["fields"]["seats"] == {"type": "integer", "min": 0}
    assert SCHEMA["properties"]["release_code"]["$ref"] == "#/$defs/code"
    assert (
        sdk["fields"]["release_code"]["max_length"]
        == SCHEMA["$defs"]["code"]["maxLength"]
    )
    with pytest.raises(ValueError):
        validate_event(notice("a" * 81))
    assert sdk["fields"]["checksum"]["max_length"] == 64
    for row in [
        dict(notice("a"), person=1),
        notice("root"),
        notice("a", n=True),
        notice("a", n=-1),
        notice("a", "b"),
        notice("a", "a", "withdrawal"),
        notice("a", kind="unsupported"),
        dict(notice("a"), seats=2),
        dict(notice("a", "b", "event"), predecessor="c"),
    ]:
        with pytest.raises(ValueError):
            validate_event(row)


def test_terminal_only():
    rows = [
        notice("r980"),
        notice("w981", "r980", "withdrawal", 0),
        notice("r970"),
        notice("w971", "r970", "withdrawal", 0),
        notice("r971", "w971", "application"),
    ]
    codes = {r["release_code"] for r in rows}
    for order in permutations(rows):
        assert terminal(order[:-1], ORG, codes) == ("pending", {})
        assert terminal([*order, order[0]], ORG, codes) == (
            "ready",
            {"w981": 0, "r971": 1},
        )
    for invalid in (
        [notice("r980", n=2)],
        [notice("fork", "r980", "application")],
        [notice("a", "b", "event"), notice("b", "a", "event")],
        [notice("q", "unbound", "application")],
    ):
        with pytest.raises(ValueError):
            terminal(rows + invalid, ORG, codes | {r["release_code"] for r in invalid})
    with pytest.raises(ValueError):
        terminal(rows, "another-owner", codes)


def test_links():
    for path in HERE.glob("*.md"):
        for target in re.findall(r"\]\(([^)]+)\)", path.read_text("utf8")):
            if "://" in target:
                continue
            filename, _, anchor = target.partition("#")
            linked = path.parent / filename if filename else path
            assert linked.is_file(), (path, target)
            if anchor:
                content = linked.read_text("utf8")
                if re.fullmatch("L[0-9]+", anchor):
                    assert 0 < int(anchor[1:]) <= len(content.splitlines())
                else:
                    assert f'id="{anchor}"' in content
