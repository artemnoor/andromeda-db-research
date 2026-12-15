# -*- coding: utf-8 -*-
from place_aggregation import aggregate_places


def _a(id, qty, targets, kind="intersecting"):
    return {"id": id, "quantity": qty, "quantity_semantics": "official_asserted", "distribution_kind": kind, "target_scope_type": "offering", "target_refs": targets, "status": "accepted"}


def test_subset_direction_is_relative_to_overlap_entry():
    a = _a("A", 100, ["O2", "O3"])
    b = _a("B", 10, ["O1", "O2"])
    ov = [{"allocation_a_ref": "B", "allocation_b_ref": "A", "overlap_kind": "subset", "subset_direction": "a_subset_b"}]
    r = aggregate_places([a, b], {"target_ids": ["O1", "O2", "O3"]}, ov)
    assert (r["status"], r["value"]) == ("exact", 100)
    ov2 = [{"allocation_a_ref": "A", "allocation_b_ref": "B", "overlap_kind": "subset", "subset_direction": "b_subset_a"}]
    r2 = aggregate_places([a, b], {"target_ids": ["O1", "O2", "O3"]}, ov2)
    assert (r2["status"], r2["value"]) == ("exact", 100)


def test_conflicting_duplicate_id_is_conflict():
    a = _a("A", 100, ["O1"])
    b = dict(a, quantity=500)
    r = aggregate_places([a, b], {"target_ids": ["O1"]})
    assert r["status"] == "conflict"


def test_unknown_status_is_not_accepted():
    a = _a("A", 100, ["O1"])
    a["status"] = "superseded"
    r = aggregate_places([a], {"target_ids": ["O1"]})
    assert r["status"] == "not_applicable"


def test_conflict_case():
    a = _a("A", 100, ["O1"], "independent")
    b = _a("B", 120, ["O1"], "independent")
    r = aggregate_places([a, b], {"target_ids": ["O1"]})
    assert r["status"] == "conflict"
