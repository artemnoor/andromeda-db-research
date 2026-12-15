# -*- coding: utf-8 -*-
"""Negative tests for Stage 03 logical model validator.

Each test copies Stage 03 artifacts into an isolated temp directory, damages one
aspect and asserts the validator reports the specific issue code. No shared
artifact is modified.
"""
from __future__ import annotations

import copy
import csv
import json
import shutil
from pathlib import Path

import pytest

import validate_logical_model as V

HERE = Path(__file__).resolve().parent
STAGE03 = HERE.parent
STAGE02 = STAGE03.parent / "stage-02"
REPO = STAGE03.parent.parent


def copy_stage03(tmp_path: Path) -> Path:
    dst = tmp_path / "stage-03"
    shutil.copytree(STAGE03, dst,
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "raw-results", "prototypes", "ADR", "evidence"))
    (dst / "contracts").mkdir(exist_ok=True)
    # copy contracts content is included by copytree; ensure
    return dst


def load_model(d: Path):
    return json.loads((d / "logical-model.json").read_text(encoding="utf-8"))


def save_model(d: Path, model):
    (d / "logical-model.json").write_text(json.dumps(model, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def comp(model, lid):
    for c in model["components"]:
        if c["logical_id"] == lid:
            return c
    raise KeyError(lid)


def codes(report):
    return {i["code"] for i in report["issues"]}


def test_validator_passes_original_artifacts():
    report = V.validate(STAGE03, STAGE02, REPO)
    assert report["ok"], report["issues"][:5]


def test_duplicate_component_id(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    m["components"][1]["logical_id"] = m["components"][0]["logical_id"]
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "DUPLICATE_COMPONENT_ID" in codes(r)


def test_missing_component_reference(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    m["components"] = [c for c in m["components"] if c["logical_id"] != "core.organization"]
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "UNKNOWN_COMPONENT_REF" in codes(r)


def test_invalid_reference_to_invariant(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    comp(m, "core.organization")["invariants"].append("INV-NOPE-999")
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "UNKNOWN_INVARIANT" in codes(r)


def test_unsupported_representation_kind(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    comp(m, "core.organization")["representation_kind"] = "eav_table"
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "UNSUPPORTED_REPRESENTATION_KIND" in codes(r)


def test_missing_logical_key(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    comp(m, "core.organization")["keys"]["primary"] = []
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "MISSING_KEY" in codes(r)


def test_contradictory_cardinality(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    rel = m["logical_relationships"][0]
    rel["optionality"] = "mandatory"
    rel["cardinality_source_to_target"] = "0..1"
    rel["cardinality_target_to_source"] = "0..1"
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "CARDINALITY_CONTRADICTION" in codes(r)


def test_two_canonical_owners(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    comp(m, "core.external_organization")["conceptual_entities"].append("ORG-001")
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "CONFLICTING_CANONICAL_OWNER" in codes(r)


def test_lost_requirement(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    rid = "REQ-ORG-01"
    for c in m["components"]:
        c["requirements"] = [x for x in c.get("requirements", []) if x != rid]
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "MISSING_REQUIREMENT_COVERAGE" in codes(r)


def test_missing_invariant_coverage(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    iid = "INV-ORG-001"
    for c in m["components"]:
        c["invariants"] = [x for x in c.get("invariants", []) if x != iid]
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "MISSING_INVARIANT_COVERAGE" in codes(r)


def test_missing_temporal_policy(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    comp(m, "core.organization")["temporal_policy"] = {"mode": "unknown_mode", "requires_history": True,
                                                       "valid_time": False, "knowledge_time": False,
                                                       "correction_policy": "", "deletion_policy": "", "time_precision": ""}
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "MISSING_TEMPORAL_POLICY" in codes(r)


def test_missing_history_policy(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    comp(m, "core.organization")["temporal_policy"]["requires_history"] = False
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "MISSING_HISTORY_POLICY" in codes(r)


def test_missing_required_provenance(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    comp(m, "adm.seat_allocation")["provenance_policy"]["required"] = False
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "MISSING_PROVENANCE_POLICY" in codes(r)


def test_module_boundary_violation(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    c = comp(m, "core.organization")
    c["module_id"] = "MOD-ANALYTICS"
    c["canonical_owner"] = "MOD-ANALYTICS"
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "MODULE_BOUNDARY_VIOLATION" in codes(r)


def test_cyclic_dependency(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    comp(m, "adm.seat_aggregate")["derived_dependencies"] = ["cur.individual_trajectory"]
    comp(m, "cur.individual_trajectory")["derived_dependencies"] = ["adm.seat_aggregate"]
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "CYCLIC_DEPENDENCY" in codes(r)


def test_conflicting_publication_policy(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    comp(m, "adm.seat_aggregate")["publication_policy"] = "canonical_release"
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "CONFLICTING_PUBLICATION_POLICY" in codes(r)


def test_missing_access_policy(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    comp(m, "adm.seat_aggregate")["access_policy"] = {"classification": "", "rls_scope": "", "read_roles": [], "write_roles": []}
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "MISSING_ACCESS_POLICY" in codes(r)


def test_missing_conceptual_projection(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    m["conceptual_projection"] = [p for p in m["conceptual_projection"] if p["conceptual_entity_id"] != "ORG-001"]
    save_model(d, m)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "MISSING_CONCEPT_PROJECTION" in codes(r)


def test_missing_attribute_mapping(tmp_path):
    d = copy_stage03(tmp_path)
    p = d / "logical-attributes.csv"
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f)); fields = list(rows[0].keys())
    rows = [r for r in rows if r["source_attribute_id"] != "ATT-001-01"]
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "MISSING_ATTRIBUTE_MAPPING" in codes(r)


def test_missing_relationship_mapping(tmp_path):
    d = copy_stage03(tmp_path)
    p = d / "logical-relationships.csv"
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f)); fields = list(rows[0].keys())
    rows = [r for r in rows if r["conceptual_relationship_id"] != "REL-001"]
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "MISSING_RELATIONSHIP_MAPPING" in codes(r)


def test_missing_csv_artifact(tmp_path):
    d = copy_stage03(tmp_path)
    (d / "conceptual-to-logical.csv").unlink()
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "MISSING_ARTIFACT" in codes(r)


def test_invalid_scenario_pass_analytical_only(tmp_path):
    d = copy_stage03(tmp_path)
    p = d / "stage04-scenarios.csv"
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f)); fields = list(rows[0].keys())
    rows[0]["status"] = "PASS"
    rows[0]["verification_method"] = "ANALYTICAL_ONLY"
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    r = V.validate(d, STAGE02, REPO, check_contracts=False)
    assert "INVALID_SCENARIO_STATUS" in codes(r)
