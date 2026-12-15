# -*- coding: utf-8 -*-
import copy

import pytest

from conftest import load_fixture, issues_for, codes


POSITIVE = ["real_bmstu_slice.json", "real_itmo_slice.json", "real_urfu_slice.json", "provenance.json", "career.json", "extensibility.json", "governance.json"]


@pytest.mark.parametrize("name", POSITIVE)
def test_positive_fixture(name):
    issues = issues_for(load_fixture(name))
    assert issues == [], (name, issues[:5])


def test_itmo_hierarchy():
    f = issues_for(load_fixture("real_itmo_slice.json"))
    assert f == []
    # two different programs use direction 01.03.02; identities are distinct
    data = load_fixture("real_itmo_slice.json")
    programs = [e for e in data["entities"] if e["entity_id"] == "PRG-005"]
    assert len({e["instance_id"] for e in programs}) == 2
    assert len({e["properties"]["name"] for e in programs}) == 2
    assert all(e["properties"]["direction_ref"] == "direction:itmo:01.03.02" for e in programs)


def test_urfu_branches():
    data = load_fixture("real_urfu_slice.json")
    assert issues_for(data) == []
    units = {e["instance_id"]: e for e in data["entities"] if e["entity_id"] == "ORG-003"}
    assert "филиал" in units["unit:urfu:nti"]["properties"]["name"]
    assert units["unit:urfu:nti"]["properties"]["unit_type_id"] == "unittype:institute"
    # two same-name programs at different education levels, distinct IDs
    programs = [e for e in data["entities"] if e["entity_id"] == "PRG-005"]
    assert len(programs) == 2
    assert len({p["instance_id"] for p in programs}) == 2
    assert {p["properties"]["name"] for p in programs} == {"Биология"}


def test_joint_program():
    # Synthetic but structurally complete joint program: two owners + agreement edition.
    data = {
        "context": {}, "entities": [], "relationships": [],
    }
    def add(e, r=None):
        data["entities"].append(e)
        if r:
            data["relationships"].extend(r)
    add({"entity_id": "ORG-001", "instance_id": "org:a", "properties": {"official_name": "A", "organization_kind": "university", "status": "active"}})
    add({"entity_id": "ORG-001", "instance_id": "org:b", "properties": {"official_name": "B", "organization_kind": "university", "status": "active"}})
    add({"entity_id": "PRG-001", "instance_id": "level:bachelor", "properties": {"code": "bachelor", "name": "Бакалавриат", "ordinal": 1, "definition": "Уровень."}})
    add({"entity_id": "PRG-004", "instance_id": "direction:joint", "properties": {"organization_ref": "org:a", "level_ref": "level:bachelor", "official_code": "01.03.02", "name": "Направление", "status": "active"}}, [
        {"relationship_id": "REL-018", "source_id": "direction:joint", "target_id": "org:a"},
        {"relationship_id": "REL-020", "source_id": "direction:joint", "target_id": "level:bachelor"}])
    add({"entity_id": "PRG-005", "instance_id": "program:joint", "properties": {"owning_organizations": ["org:a", "org:b"], "direction_ref": "direction:joint", "name": "Совместная программа", "program_kind": "joint", "status": "active"}}, [
        {"relationship_id": "REL-021", "source_id": "program:joint", "target_id": "direction:joint"},
        {"relationship_id": "REL-022", "source_id": "program:joint", "target_id": "org:a"},
        {"relationship_id": "REL-022", "source_id": "program:joint", "target_id": "org:b"}])
    add({"entity_id": "PRV-003", "instance_id": "document:joint", "properties": {"issuer_ref": "org:a", "title": "Соглашение", "document_type": "agreement", "status": "active"}})
    add({"entity_id": "PRV-004", "instance_id": "edition:joint", "properties": {"document_ref": "document:joint", "edition_label": "1", "status": "active"}}, [
        {"relationship_id": "REL-107", "source_id": "edition:joint", "target_id": "document:joint"}])
    add({"entity_id": "ORG-009", "instance_id": "agreement:joint", "properties": {"title": "Соглашение о совместной программе", "program_ref": "program:joint", "agreement_document_edition_ref": "edition:joint", "participants": ["org:a", "org:b"], "status": "active", "valid_period": {"start": "2026-01-01", "end": None}}}, [
        {"relationship_id": "REL-015", "source_id": "agreement:joint", "target_id": "program:joint"},
        {"relationship_id": "REL-016", "source_id": "agreement:joint", "target_id": "org:a"},
        {"relationship_id": "REL-016", "source_id": "agreement:joint", "target_id": "org:b"},
        {"relationship_id": "REL-017", "source_id": "agreement:joint", "target_id": "edition:joint"}])
    assert issues_for(data) == []
    # one owner is not a joint program
    program = next(e for e in data["entities"] if e["instance_id"] == "program:joint")
    program["properties"]["owning_organizations"] = ["org:a"]
    assert "INV-ORG-004" in codes(issues_for(data))


def test_profile_links():
    data = load_fixture("real_bmstu_slice.json")
    assert issues_for(data) == []
    profile = next(e for e in data["entities"] if e["entity_id"] == "PRG-006")
    rels = {r["relationship_id"] for r in data["relationships"] if r["source_id"] == profile["instance_id"]}
    assert {"REL-023", "REL-179", "REL-180", "REL-181"} <= rels


def test_branch_status_separate_from_unit_type():
    data = load_fixture("real_urfu_slice.json")
    branch = next(e for e in data["entities"] if e["instance_id"] == "unit:urfu:nti")
    assert branch["properties"]["unit_type_id"] == "unittype:institute"
    assert branch["properties"]["branch_status"] == "branch"


def test_admission_basis():
    from pathlib import Path
    import json
    model = json.load(open(Path(__file__).resolve().parents[1] / "domain-model.json", encoding="utf-8"))
    basis = next(e for e in model["entities"] if e["entity_id"] == "ADM-021")
    assert basis["canonical_name_ru"] == "Основание поступления"
    assert "bvi" in next(a for a in model["attributes"] if a["entity_id"] == "ADM-021" and a["semantic_name"] == "basis_kind")["allowed_values"]


def test_org_relation_types():
    data = load_fixture("real_urfu_slice.json")
    rels = [e for e in data["entities"] if e["entity_id"] == "ORG-005"]
    kinds = {r["properties"]["relation_kind"] for r in rels}
    assert "administrative_subordination" in kinds
    assert "territorial_affiliation" in kinds


def test_campus_not_branch():
    data = load_fixture("real_urfu_slice.json")
    campus = [e for e in data["entities"] if e["entity_id"] == "ORG-006"]
    branch = [e for e in data["entities"] if e["entity_id"] == "ORG-003" and "филиал" in e["properties"]["name"]]
    assert campus and branch
    assert campus[0]["instance_id"] != branch[0]["instance_id"]


def test_implementation_forms():
    data = load_fixture("real_bmstu_slice.json")
    impl = [e for e in data["entities"] if e["entity_id"] == "PRG-007"][0]
    assert impl["properties"]["study_form"] == "очная"
    assert impl["properties"]["language"] == "ru"
    assert impl["properties"]["duration"] == 72


def test_curriculum_item_forms():
    data = load_fixture("real_bmstu_slice.json")
    items = [e for e in data["entities"] if e["entity_id"] == "CUR-007"]
    assert len(items) == 6
    assert {i["properties"]["semester"] for i in items} == {1, 2, 3, 4, 5, 6}
    assert all("audited_hours" in i["properties"]["workload"] for i in items)
    assert next(i for i in items if i["properties"]["semester"] == 6)["properties"]["assessment_forms"] == ["assessment:exam"]


def test_offering_pool_cardinality():
    data = load_fixture("real_bmstu_slice.json")
    pool = [e for e in data["entities"] if e["entity_id"] == "ADM-007"][0]
    alloc = [e for e in data["entities"] if e["entity_id"] == "ADM-008"][0]
    assert pool["instance_id"] in alloc["properties"]["target_refs"]
    assert alloc["properties"]["quantity"] == 4


def test_achievement_rule():
    # A rule with zero points is a known zero, not unknown.
    ent = {"entity_id": "ADM-015", "instance_id": "ach:0", "properties": {
        "campaign_ref": "campaign:bmstu:2026", "achievement_name": "Олимпиада", "additional_points": 0, "rule_version": "1"}, "recorded_at": "2026-12-15T00:00:00+00:00"}
    base = load_fixture("real_bmstu_slice.json")
    base["entities"].append(ent)
    base["relationships"].append({"relationship_id": "REL-060", "source_id": "ach:0", "target_id": "campaign:bmstu:2026"})
    issues = issues_for(base)
    assert issues == [], issues[:5]


def test_missing_candidate_evidence_does_not_fail_provenance():
    data = load_fixture("provenance.json")
    assert issues_for(data) == []
    ev = [e for e in data["entities"] if e["entity_id"] == "PRV-008" and e["properties"]["availability_status"] == "missing"]
    assert ev


def test_taxonomy_versions():
    from conftest import load_fixture, issues_for
    # Synthetic two-version taxonomy: categories from different versions cannot be mixed.
    base = load_fixture("provenance.json")
    base["entities"] += [
        {"entity_id": "CLS-001", "instance_id": "tax:a", "properties": {"taxonomy_key": "a", "name": "A", "purpose": "test", "status": "active"}},
        {"entity_id": "CLS-002", "instance_id": "tv:a:1", "properties": {"taxonomy_ref": "tax:a", "version_label": "1", "definition_digest": "a" * 64, "status": "published"}},
        {"entity_id": "CLS-002", "instance_id": "tv:a:2", "properties": {"taxonomy_ref": "tax:a", "version_label": "2", "definition_digest": "b" * 64, "status": "published"}},
        {"entity_id": "CLS-003", "instance_id": "cat:a:1:x", "properties": {"taxonomy_version_ref": "tv:a:1", "code": "x", "name": "X", "definition": "x", "ordinal": 1}},
        {"entity_id": "CLS-003", "instance_id": "cat:a:2:x", "properties": {"taxonomy_version_ref": "tv:a:2", "code": "x", "name": "X", "definition": "x", "ordinal": 1}},
    ]
    base["relationships"] += [
        {"relationship_id": "REL-097", "source_id": "tv:a:1", "target_id": "tax:a"},
        {"relationship_id": "REL-097", "source_id": "tv:a:2", "target_id": "tax:a"},
        {"relationship_id": "REL-098", "source_id": "cat:a:1:x", "target_id": "tv:a:1"},
        {"relationship_id": "REL-098", "source_id": "cat:a:2:x", "target_id": "tv:a:2"},
    ]
    assert issues_for(base) == []


def test_classification_review_requires_decision():
    from conftest import load_fixture, issues_for
    data = load_fixture("provenance.json")
    data["entities"] += [
        {"entity_id": "CLS-001", "instance_id": "tax:a", "properties": {"taxonomy_key": "a", "name": "A", "purpose": "test", "status": "active"}},
        {"entity_id": "CLS-002", "instance_id": "tv:a:1", "properties": {"taxonomy_ref": "tax:a", "version_label": "1", "definition_digest": "a" * 64, "status": "published"}},
        {"entity_id": "CLS-003", "instance_id": "cat:a:1:x", "properties": {"taxonomy_version_ref": "tv:a:1", "code": "x", "name": "X", "definition": "x", "ordinal": 1}},
        {"entity_id": "CLS-004", "instance_id": "run:a", "properties": {"taxonomy_version_ref": "tv:a:1", "method_kind": "manual", "input_digest": "b" * 64, "started_at": "2026-12-15T00:00:00+00:00", "status": "completed"}},
        {"entity_id": "CUR-005", "instance_id": "discipline:test", "properties": {"canonical_name": "Тестовая дисциплина", "discipline_kind": "discipline", "identity_basis": "internal id", "status": "active"}},
        {"entity_id": "CUR-006", "instance_id": "content:test", "properties": {"discipline_ref": "discipline:test", "content_version": "1", "description_text": "Содержание", "input_digest": "c" * 64, "status": "active"}},
        {"entity_id": "CLS-005", "instance_id": "cls:a", "properties": {"target_ref": "content:test", "taxonomy_version_ref": "tv:a:1", "category_refs": ["cat:a:1:x"], "review_status": "needs_review", "run_ref": "run:a", "input_digest": "b" * 64, "created_at": "2026-12-15T00:00:00+00:00"}},
    ]
    data["relationships"] += [
        {"relationship_id": "REL-097", "source_id": "tv:a:1", "target_id": "tax:a"},
        {"relationship_id": "REL-098", "source_id": "cat:a:1:x", "target_id": "tv:a:1"},
        {"relationship_id": "REL-100", "source_id": "run:a", "target_id": "tv:a:1"},
        {"relationship_id": "REL-101", "source_id": "cls:a", "target_id": "run:a"},
        {"relationship_id": "REL-102", "source_id": "cls:a", "target_id": "cat:a:1:x"},
    ]
    assert issues_for(data) == []
    data["entities"][-1]["properties"]["review_status"] = "approved"
    assert "INV-CLS-001" in codes(issues_for(data))


def test_program_rename():
    from temporal_identity import apply_identity_change
    state = apply_identity_change({"program:a": {"id": "a", "name": "Old", "status": "active"}},
                                  {"change_kind": "rename", "source_refs": ["program:a"], "target_refs": ["program:a"],
                                   "decision_ref": "D1", "new_name": "New"})
    assert "program:a" in state and state["program:a"]["name"] == "New"
    assert state["program:a"]["previous_names"] == ["Old"]


def test_direction_scope():
    data = load_fixture("real_itmo_slice.json")
    direction = next(e for e in data["entities"] if e["entity_id"] == "PRG-004")
    assert direction["properties"]["organization_ref"] == "org:itmo"
    assert direction["properties"]["level_ref"] == "level:bachelor"
    # A broken required reference is a semantic error, not a silent fallback.
    direction["properties"]["organization_ref"] = "org:missing"
    assert "MISSING_REFERENCE" in codes(issues_for(data))


def test_pool_axes():
    data = load_fixture("real_bmstu_slice.json")
    pool = next(e for e in data["entities"] if e["entity_id"] == "ADM-007")
    assert pool["properties"]["funding_type_ref"] == "funding:budget"
    assert pool["properties"]["quota_type_ref"] == "quota:targeted"


def test_campaign_dates_unknown():
    from conftest import issues_for
    data = load_fixture("real_bmstu_slice.json")
    data["entities"].append({"entity_id": "ADM-002", "instance_id": "event:unknown", "properties": {
        "campaign_ref": "campaign:bmstu:2026", "label": "Срок не указан точно", "stage_kind": "submission",
        "time_value": {"unknown": True}}})
    data["relationships"].append({"relationship_id": "REL-031", "source_id": "event:unknown", "target_id": "campaign:bmstu:2026"})
    assert issues_for(data) == []


def test_statistics_scope():
    from conftest import issues_for
    data = load_fixture("real_bmstu_slice.json")
    assert issues_for(data) == []
    data["entities"].append({"entity_id": "ADM-019", "instance_id": "stat:1", "properties": {
        "campaign_year": 2026, "subject_scope": ["direction:bmstu:01.03.02"], "stage": "final",
        "score_kind": "passing", "score_value": {"status": "not_stated"}, "admitted_count": 0}})
    data["relationships"] += [
        {"relationship_id": "REL-069", "source_id": "stat:1", "target_id": "campaign:bmstu:2026"},
        {"relationship_id": "REL-070", "source_id": "stat:1", "target_id": "direction:bmstu:01.03.02"},
    ]
    assert issues_for(data) == []


def test_tuition_conflict():
    data = load_fixture("provenance.json")
    assert issues_for(data) == []
    fact = next(e for e in data["entities"] if e["entity_id"] == "PRV-010")
    fact["properties"]["status"] = "accepted"
    assert "INV-PRV-001" not in codes(issues_for(data))


def test_plan_unavailable():
    from conftest import issues_for
    data = load_fixture("real_bmstu_slice.json")
    plan = next(e for e in data["entities"] if e["instance_id"] == "plan:bmstu:01.03.02-01:2026")
    plan["properties"]["status"] = "unavailable"
    data["entities"] = [e for e in data["entities"] if e["entity_id"] != "CUR-007"]
    data["relationships"] = [r for r in data["relationships"] if not r["source_id"].startswith("item:")]
    assert issues_for(data) == []
    assert "INV-CUR-003" not in codes(issues_for(data))


def test_plan_editions():
    from conftest import issues_for
    data = load_fixture("real_bmstu_slice.json")
    old = next(e for e in data["entities"] if e["entity_id"] == "CUR-002")
    new = copy.deepcopy(old)
    new["instance_id"] = "plan-edition:bmstu:01.03.02-01:2027:1"
    new["properties"]["version_label"] = "2027.1"
    new["properties"]["applicability_year"] = 2027
    new["properties"]["effective_period"] = {"start": "2027-09-01", "end": "2028-09-01"}
    data["entities"].append(new)
    data["relationships"].append({"relationship_id": "REL-075", "source_id": new["instance_id"], "target_id": "plan:bmstu:01.03.02-01:2026"})
    assert issues_for(data) == []


def test_multiple_classification_results(model_data):
    assert any(e["entity_id"] == "CLS-005" for e in model_data["entities"])
    attr = next(a for a in model_data["attributes"] if a["entity_id"] == "CLS-005" and a["semantic_name"] == "category_refs")
    assert attr["cardinality"] in {"1..*", "1"}
    assert any(i["rule_id"] == "INV-CLS-001" for i in model_data["invariants"])


def test_elective_trajectory(model_data):
    assert {"CUR-009", "CUR-010"} <= {e["entity_id"] for e in model_data["entities"]}
    assert any(i["rule_id"] == "INV-CUR-002" for i in model_data["invariants"])


def test_reference_link_consistency():
    data = load_fixture("real_bmstu_slice.json")
    assert issues_for(data) == []
    # owning_organizations says one owner but REL-022 points to another organization
    program = next(e for e in data["entities"] if e["instance_id"] == "program:bmstu:01.03.02-01")
    data["entities"].append({"entity_id": "ORG-001", "instance_id": "org:other", "properties": {
        "official_name": "Другая организация", "organization_kind": "university", "status": "active"}})
    rel = next(r for r in data["relationships"] if r["relationship_id"] == "REL-022")
    rel["target_id"] = "org:other"
    assert "INV-REF-001" in codes(issues_for(data))
