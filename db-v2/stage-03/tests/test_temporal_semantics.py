# -*- coding: utf-8 -*-
"""Defect A: temporal semantics unified with Stage 02 reference (>=10 tests)."""
from __future__ import annotations

import copy

import pytest
import logical_guards as G
from stage031_helpers import sha  # noqa: F401


def _v(vid="v1", value=500000, **over):
    v = {
        "id": vid, "value": value,
        "valid_from": "2026-01-01", "valid_to": "2027-01-01",
        "recorded_at": "2026-05-01T00:00:00+00:00",
        "status": "accepted",
    }
    v.update(over)
    return v


def test_unknown_boundary_is_not_infinity_basic():
    versions = [_v("u1", 123, valid_from=None, valid_to="2027-01-01")]
    assert G.boundary_state(None) == "unknown"
    assert G._period_contains(versions[0], __import__("datetime").date(2026, 3, 1)) is None
    out = G.bitemporal_value_at(versions, "2026-03-01", "2026-06-01T00:00:00+00:00")
    assert out["status"] == "unknown" and out["reason"] == "valid_period_unknown"
    assert out["value"] is None
    assert out["candidates"] == [123]


def test_unknown_right_boundary_not_infinity():
    versions = [_v("u2", 456, valid_from="2026-01-01", valid_to=None)]
    out = G.bitemporal_value_at(versions, "2030-01-01", "2026-06-01T00:00:00+00:00")
    assert out["status"] == "unknown" and out["reason"] == "valid_period_unknown"
    assert out["value"] is None


def test_explicit_open_boundaries_work_and_unknown_flag():
    start_open = _v("o1", 777, valid_from=None, valid_to="2027-01-01", valid_from_open=True)
    end_open = _v("o2", 888, valid_from="2026-01-01", valid_to=None, valid_to_open=True)
    assert G.bitemporal_value_at([start_open], "2020-01-01", "2026-06-01T00:00:00+00:00")["value"] == 777
    assert G.bitemporal_value_at([end_open], "2030-01-01", "2026-06-01T00:00:00+00:00")["value"] == 888
    unknown_flag = _v("u3", 1, valid_from=None, valid_to=None, unknown=True)
    assert G.bitemporal_value_at([unknown_flag], "2026-03-01", "2026-06-01T00:00:00+00:00")["status"] == "unknown"
    assert G.validate_interval(None, None, from_open=True, to_open=True)["state"] == "open"
    assert G.validate_interval(None, None)["state"] == "partial"
    with pytest.raises(G.GuardError) as e:
        G.boundary_state("unknown", explicit_open=True)
    assert e.value.code == "open_with_unknown"


def test_half_open_end_exclusive_and_empty_interval_never_active():
    versions = [_v("v1", 500000)]
    # valid_to excluded
    assert G.bitemporal_value_at(versions, "2027-01-01", "2026-06-01T00:00:00+00:00")["status"] == "unknown"
    assert G.bitemporal_value_at(versions, "2026-12-31", "2026-06-01T00:00:00+00:00")["value"] == 500000
    empty = _v("e1", 1, valid_from="2026-01-01", valid_to="2026-01-01")
    assert G.validate_interval("2026-01-01", "2026-01-01")["empty"] is True
    assert G._period_contains(empty, __import__("datetime").date(2026, 1, 1)) is False
    assert G.bitemporal_value_at([empty], "2026-01-01", "2026-06-01T00:00:00+00:00")["status"] == "unknown"


def test_interval_validation_rejects_reversed_and_open_with_value():
    with pytest.raises(G.GuardError) as e:
        G.validate_interval("2026-02-01", "2026-01-01")
    assert e.value.code == "invalid_interval"
    with pytest.raises(G.GuardError) as e:
        G.validate_interval("2026-01-01", None, from_open=True)
    assert e.value.code == "open_with_value"
    with pytest.raises(G.GuardError) as e:
        G.validate_interval(None, "2026-01-01", to_open=True)
    assert e.value.code == "open_with_value"


def test_known_at_uses_recorded_at_only_no_observed_fallback():
    versions = [_v("v1", 500000, observed_at="2026-02-01T00:00:00+00:00")]
    out = G.bitemporal_value_at(versions, "2026-03-01", "2026-04-01T00:00:00+00:00")
    assert out["status"] == "unknown" and out["reason"] == "no_known_valid_assertion"
    no_record = _v("v2", 1, recorded_at=None, observed_at="2026-02-01T00:00:00+00:00")
    out2 = G.bitemporal_value_at([no_record], "2026-03-01", "2026-06-01T00:00:00+00:00")
    assert out2["status"] == "unknown"
    assert "v2" in out2["knowledge_unknown_ids"]
    # known_at list helper also only uses recorded_at
    assert G.known_at([{"id": "a", "recorded_at": "2026-05-01T00:00:00+00:00"},
                       {"id": "b", "observed_at": "2026-01-01T00:00:00+00:00"}],
                      "2026-06-01T00:00:00+00:00") == [{"id": "a", "recorded_at": "2026-05-01T00:00:00+00:00"}]


def test_retro_correction_appends_without_mutating_prior_versions():
    original = [_v("v1", 500000)]
    snapshot = copy.deepcopy(original)
    corrected = G.retro_correct(original, {
        "id": "v2", "value": 520000, "subject_ref": "T1", "predicate": "price",
        "valid_from": "2026-01-01", "valid_to": "2027-01-01",
        "recorded_at": "2026-09-10T00:00:00+00:00", "status": "accepted",
    })
    assert original == snapshot
    assert corrected[0] == original[0]
    assert corrected[1]["supersedes"] == "v1" and corrected[1]["version"] == 1
    assert G.bitemporal_value_at(corrected, "2026-03-01", "2026-06-01T00:00:00+00:00")["value"] == 500000
    assert G.bitemporal_value_at(corrected, "2026-03-01", "2026-10-01T00:00:00+00:00")["value"] == 520000
    with pytest.raises(G.GuardError) as e:
        G.retro_correct(original, {"id": "x", "value": 1, "recorded_at": None})
    assert e.value.code == "correction_requires_recorded_at"


def test_retraction_semantics_before_and_after_known_at():
    retracted = _v("v1", 500000, status="retracted", retracted_at="2026-08-01T00:00:00+00:00")
    # was still known before retraction timestamp
    assert G.bitemporal_value_at([retracted], "2026-03-01", "2026-06-01T00:00:00+00:00")["value"] == 500000
    assert G.bitemporal_value_at([retracted], "2026-03-01", "2026-09-01T00:00:00+00:00")["status"] == "unknown"
    # retracted without timestamp is not active
    no_ts = _v("v2", 1, status="retracted", retracted_at=None)
    assert G.value_at([no_ts], "2026-03-01")["status"] == "unknown"
    assert G.bitemporal_value_at([no_ts], "2026-03-01", "2026-06-01T00:00:00+00:00")["status"] == "unknown"


def test_status_history_partial_corrections():
    rec = _v("v1", 500000, status="accepted", status_history=[
        {"at": "2026-05-01T00:00:00+00:00", "status": "accepted"},
        {"at": "2026-08-01T00:00:00+00:00", "status": "retracted"},
    ])
    assert G.bitemporal_value_at([rec], "2026-03-01", "2026-06-01T00:00:00+00:00")["value"] == 500000
    assert G.bitemporal_value_at([rec], "2026-03-01", "2026-09-01T00:00:00+00:00")["status"] == "unknown"
    # before first history entry status is unknown, not assumed accepted
    early = _v("v2", 10, recorded_at="2026-04-01T00:00:00+00:00", status_history=[
        {"at": "2026-06-01T00:00:00+00:00", "status": "accepted"},
    ])
    assert G.bitemporal_value_at([early], "2026-03-01", "2026-05-01T00:00:00+00:00")["status"] == "unknown"


def test_supersedes_chain_latest_visible_wins():
    versions = [
        _v("v1", 1, recorded_at="2026-05-01T00:00:00+00:00"),
        _v("v2", 2, recorded_at="2026-06-01T00:00:00+00:00", supersedes="v1"),
        _v("v3", 3, recorded_at="2026-09-01T00:00:00+00:00", supersedes="v2"),
    ]
    as_of_known = "2026-07-01T00:00:00+00:00"
    out = G.bitemporal_value_at(versions, "2026-03-01", as_of_known)
    assert out["status"] == "known" and out["value"] == 2
    out2 = G.bitemporal_value_at(versions, "2026-03-01", "2026-10-01T00:00:00+00:00")
    assert out2["value"] == 3


def test_conflicting_accepted_values_contradictory_no_order_winner():
    vals = [
        _v("v1", 500000, recorded_at="2026-05-01T00:00:00+00:00"),
        _v("v2", 520000, recorded_at="2026-06-01T00:00:00+00:00"),
    ]
    out = G.bitemporal_value_at(vals, "2026-03-01", "2026-06-01T00:00:00+00:00")
    assert out["status"] == "contradictory" and out["value"] is None
    out_rev = G.bitemporal_value_at(list(reversed(vals)), "2026-03-01", "2026-06-01T00:00:00+00:00")
    assert out_rev["status"] == "contradictory"
    assert out_rev["assertions"] == out["assertions"]


def test_canonical_value_equality_type_aware():
    # dict key order is normalized; numbers vs booleans are distinct canonical types
    v1 = _v("v1", {"b": 2, "a": 1})
    v2 = _v("v2", {"a": 1, "b": 2})
    out = G.bitemporal_value_at([v1, v2], "2026-03-01", "2026-06-01T00:00:00+00:00")
    assert out["status"] == "known" and out["value"] == {"a": 1, "b": 2}
    v3 = _v("v3", True)
    v4 = _v("v4", 1)
    conflict = G.bitemporal_value_at([v3, v4], "2026-03-01", "2026-06-01T00:00:00+00:00")
    assert conflict["status"] == "contradictory"


def test_timezone_naive_rejected_and_same_day_preserved():
    with pytest.raises(G.GuardError) as e:
        G.validate_event_ordering(observed_at="2026-09-01T09:00:00", recorded_at="2026-09-01T10:00:00")
    assert e.value.code == "naive_observed_at"
    # datetime parse naive rejected directly
    with pytest.raises(G.GuardError) as e2:
        G._parse_dt("2026-09-01T09:00:00", "t")
    assert e2.value.code == "naive_t"
    # bitemporal invalid known_at returns unknown explicit reason (no naive comparison)
    out = G.bitemporal_value_at([_v("v1", 1)], "2026-03-01", "2026-06-01T00:00:00")
    assert out["status"] == "unknown" and out["reason"] == "invalid_known_at"
    # timezone offset normalized UTC; same day order preserved
    ordered = G.validate_event_ordering(
        observed_at="2026-09-01T09:00:00+03:00",
        recorded_at="2026-09-01T07:00:00+00:00",
        decided_at="2026-09-01T10:00:00+03:00",
        published_at="2026-09-01T11:00:00+03:00")
    assert ordered["observed_at"].hour == 6 and ordered["recorded_at"].hour == 7
    assert ordered["decided_at"].hour == 7
    assert ordered["published_at"] == __import__("datetime").datetime(2026, 9, 1, 8, 0, tzinfo=__import__("datetime").timezone.utc)


def test_published_at_retraction_and_retracted_without_timestamp():
    pubs = [
        {"id": "p1", "published_at": "2026-01-01T00:00:00+00:00", "retracted_at": "2026-03-01T00:00:00+00:00"},
        {"id": "p2", "published_at": "2026-01-01T00:00:00+00:00"},
        {"id": "p3", "published_at": "2026-01-01T00:00:00+00:00", "status": "retracted"},
    ]
    assert {p["id"] for p in G.published_at(pubs, "2026-02-01T00:00:00+00:00")} == {"p1", "p2"}
    assert {p["id"] for p in G.published_at(pubs, "2026-04-01T00:00:00+00:00")} == {"p2"}
    # status retracted without retracted_at never active
    assert "p3" not in {p["id"] for p in G.published_at(pubs, "2026-02-01T00:00:00+00:00")}


def test_history_and_future_change_hidden_before_valid_date():
    v1 = _v("v1", 10, recorded_at="2026-01-01T00:00:00+00:00")
    future = _v("v2", 20, valid_from="2026-04-01", valid_to="2027-01-01",
                recorded_at="2026-02-01T00:00:00+00:00")
    versions = [future, v1]
    assert G.history(versions)[0]["id"] == "v1"
    assert G.value_at(versions, "2026-03-01")["value"] == 10
    assert G.value_at(versions, "2026-04-01")["status"] == "contradictory"  # both accepted overlap after future.
    future2 = _v("v3", 20, valid_from="2026-04-01", valid_to="2027-01-01",
                 recorded_at="2026-02-01T00:00:00+00:00", supersedes="v1")
    assert G.bitemporal_value_at([v1, future2], "2026-03-01", "2026-03-01T00:00:00+00:00")["value"] == 10
    assert G.bitemporal_value_at([v1, future2], "2026-04-01", "2026-03-01T00:00:00+00:00")["value"] == 20
