# -*- coding: utf-8 -*-
"""Defect D: publication content/validation/activation separation and manifest guards."""
from __future__ import annotations

import pytest
import logical_guards as G
from stage031_helpers import (
    default_manifest, make_manifest_entry, make_release, make_validation, sha,
)

REQ = ["core.organization", "adm.seat_allocation"]


def test_release_finite_state_machine_transitions():
    assert G.validate_release_transition("draft", "validated") == "validated"
    assert G.validate_release_transition("validated", "archived") == "archived"
    assert G.validate_release_transition("validated", "retracted") == "retracted"
    assert G.validate_release_transition("archived", "retracted") == "retracted"
    for old, new in [("draft", "archived"), ("draft", "retracted"), ("validated", "active"),
                     ("validated", "draft"), ("retracted", "validated"), ("archived", "draft")]:
        with pytest.raises(G.GuardError) as e:
            G.validate_release_transition(old, new)
        assert e.value.code == "invalid_release_transition", (old, new)


def test_release_content_immutable_after_validation_and_delete_implicit():
    entries = default_manifest()
    old = make_release("R1", "rk1", "validated", entries)
    G.validate_release_update(old, dict(old))
    # status transition validated->archived allowed if content unchanged
    G.validate_release_update(old, dict(old, status="archived"))
    # content mutation after validation rejected
    for field, value in [("manifest_digest", sha("tampered")), ("scope_org_ref", "ORG-B"),
                         ("release_key", "rk-changed"), ("source_bundle_digest", sha("bundle"))]:
        with pytest.raises(G.GuardError) as e:
            G.validate_release_update(old, dict(old, **{field: value}))
        assert e.value.code == "release_immutable", field
    # draft can change content before validation
    draft = make_release("R2", "rk2", "draft", entries)
    assert G.validate_release_update(draft, dict(draft, manifest_digest=sha("new")))["manifest_digest"] == sha("new")


def test_manifest_validation_required_components_digest_closure():
    entries = default_manifest()
    info = G.validate_release_manifest(entries, required_components=REQ,
                                       component_registry=["core.organization", "adm.seat_allocation"])
    assert info["entries_count"] == 2
    assert info["required_components_present"] == sorted(REQ)
    assert info["references_checked"] == 1
    # missing required component
    only_org = [make_manifest_entry("core.organization", "org-1")]
    with pytest.raises(G.GuardError) as e:
        G.validate_release_manifest(only_org, required_components=REQ)
    assert e.value.code == "manifest_incomplete"
    # duplicate entry
    dup = entries + [dict(entries[0])]
    with pytest.raises(G.GuardError) as e:
        G.validate_release_manifest(dup, required_components=REQ)
    assert e.value.code == "manifest_duplicate_entry"
    # unknown component
    bad_comp = default_manifest() + [make_manifest_entry("unknown.component", "x1")]
    with pytest.raises(G.GuardError) as e:
        G.validate_release_manifest(bad_comp, component_registry=["core.organization", "adm.seat_allocation"])
    assert e.value.code == "manifest_unknown_component"
    # schema mismatch
    with pytest.raises(G.GuardError) as e:
        G.validate_release_manifest(entries, component_schemas={"core.organization": "v2"})
    assert e.value.code == "manifest_schema_mismatch"
    # reference closure: dangling reference rejected
    dangling = default_manifest()
    dangling[1]["references"] = [{"component_id": "core.organization", "row_version_ref": "missing"}]
    with pytest.raises(G.GuardError) as e:
        G.validate_release_manifest(dangling, required_components=REQ)
    assert e.value.code == "manifest_reference_not_closed"
    # invalid content digest
    bad_digest = default_manifest()
    bad_digest[0]["content_digest"] = "short"
    with pytest.raises(G.GuardError) as e:
        G.validate_release_manifest(bad_digest)
    assert e.value.code == "invalid_content_digest"
    # deterministic digest independent of entry order
    assert G.manifest_digest(entries) == G.manifest_digest(list(reversed(entries)))


def test_validation_record_bound_to_manifest_digest_and_counts():
    entries = default_manifest()
    rel = make_release("R1", "rk1", "validated", entries)
    val = make_validation(rel, entries, REQ)
    G.validate_release_validation(val, release=rel, entries=entries, required_components=REQ)
    # digest mismatch against release
    with pytest.raises(G.GuardError) as e:
        G.validate_release_validation(dict(val, manifest_digest=sha("other")), release=rel)
    assert e.value.code == "validation_manifest_mismatch"
    # counts mismatch
    with pytest.raises(G.GuardError) as e:
        G.validate_release_validation(dict(val, manifest_entry_count=1), release=rel, entries=entries,
                                      required_components=REQ)
    assert e.value.code == "validation_count_mismatch"
    with pytest.raises(G.GuardError) as e:
        G.validate_release_validation(dict(val, required_component_count=1), release=rel, entries=entries,
                                      required_components=REQ)
    assert e.value.code == "validation_count_mismatch"
    # passed with errors rejected
    with pytest.raises(G.GuardError) as e:
        G.validate_release_validation(dict(val, errors=["oops"]), release=rel)
    assert e.value.code == "validation_passed_with_errors"
    # failed validation may carry errors and does not need to match passed checks
    failed = make_validation(rel, entries, REQ, status="failed")
    G.validate_release_validation(failed, release=rel, entries=entries, required_components=REQ)
    # revoked validation requires revoked_at
    with pytest.raises(G.GuardError) as e:
        G.validate_release_validation(dict(val, validation_status="revoked", revoked_at=None), release=rel)
    assert e.value.code == "missing_revocation_time"
    # activation timestamp in future relative to now rejected
    with pytest.raises(G.GuardError) as e:
        G.validate_release_validation(val, release=rel, now="2025-01-01T00:00:00+00:00")
    assert e.value.code == "validation_time_in_future"


def test_activation_requires_passed_validation_matching_digest_and_complete_manifest():
    entries = default_manifest()
    rel = make_release("R1", "rk1", "validated", entries)
    val = make_validation(rel, entries, REQ)
    acts = G.activate_release([], rel, "site", "org:A", "2026-01-01T10:00:00+00:00",
                              validation=val, manifest_entries=entries, required_components=REQ)
    assert acts[0]["validation_ref"] == val["id"]
    assert acts[0]["manifest_digest"] == rel["manifest_digest"]
    # missing validation
    with pytest.raises(G.GuardError) as e:
        G.activate_release([], rel, "site", "org:A", "2026-01-01T10:00:00+00:00",
                           manifest_entries=entries, required_components=REQ)
    assert e.value.code == "validation_missing"
    # failed validation
    failed = make_validation(rel, entries, REQ, status="failed", vid="v-fail")
    with pytest.raises(G.GuardError) as e:
        G.activate_release([], rel, "site", "org:A", "2026-01-01T10:00:00+00:00",
                           validation=failed, manifest_entries=entries, required_components=REQ)
    assert e.value.code == "validation_not_passed"
    # validation for another digest
    wrong = make_validation(rel, entries, REQ, manifest_digest=sha("other"))
    with pytest.raises(G.GuardError) as e:
        G.activate_release([], rel, "site", "org:A", "2026-01-01T10:00:00+00:00",
                           validation=wrong, manifest_entries=entries, required_components=REQ)
    assert e.value.code == "validation_manifest_mismatch"
    # missing manifest entries / required component / dangling reference
    with pytest.raises(G.GuardError) as e:
        G.activate_release([], rel, "site", "org:A", "2026-01-01T10:00:00+00:00",
                           validation=val, manifest_entries=None, required_components=REQ)
    assert e.value.code == "manifest_incomplete"
    incomplete = [make_manifest_entry("core.organization", "org-1")]
    with pytest.raises(G.GuardError) as e:
        G.activate_release([], rel, "site", "org:A", "2026-01-01T10:00:00+00:00",
                           validation=val, manifest_entries=incomplete, required_components=REQ)
    assert e.value.code == "manifest_incomplete"


def test_activation_rejects_revoked_superseded_and_digest_mismatch_manifest():
    entries = default_manifest()
    rel = make_release("R1", "rk1", "validated", entries)
    val_ok = make_validation(rel, entries, REQ, vid="v-ok", validated_at="2026-01-01T09:00:00+00:00")
    val_revoked = make_validation(rel, entries, REQ, vid="v-rev", status="revoked",
                                  validated_at="2026-01-01T09:30:00+00:00",
                                  revoked_at="2026-01-01T09:31:00+00:00", errors=["revoked"])
    with pytest.raises(G.GuardError) as e:
        G.activate_release([], rel, "site", "org:A", "2026-01-01T10:00:00+00:00",
                           validation=val_revoked, validations=[val_ok, val_revoked],
                           manifest_entries=entries, required_components=REQ)
    assert e.value.code == "validation_not_passed"
    # provided old validation when newer revoked exists -> validation_superseded
    with pytest.raises(G.GuardError) as e:
        G.activate_release([], rel, "site", "org:A", "2026-01-01T10:00:00+00:00",
                           validation=val_ok, validations=[val_ok, val_revoked],
                           manifest_entries=entries, required_components=REQ)
    assert e.value.code == "validation_superseded"
    # manifest digest mismatch with release
    rel2 = make_release("R2", "rk2", "validated", entries, manifest_digest=sha("other"))
    val2 = make_validation(rel2, entries, REQ)
    with pytest.raises(G.GuardError) as e:
        G.activate_release([], rel2, "site", "org:A", "2026-01-01T10:00:00+00:00",
                           validation=val2, manifest_entries=entries, required_components=REQ)
    assert e.value.code == "digest_mismatch"


def test_activation_one_active_history_rollback_and_already_active():
    entries = default_manifest()
    rel1 = make_release("R1", "rk1", "validated", entries)
    rel2 = make_release("R2", "rk2", "validated", entries)
    val1 = make_validation(rel1, entries, REQ)
    val2 = make_validation(rel2, entries, REQ)
    acts = G.activate_release([], rel1, "api", "global", "2026-01-01T10:00:00+00:00",
                              validation=val1, manifest_entries=entries, required_components=REQ)
    with pytest.raises(G.GuardError) as e:
        G.activate_release(acts, rel1, "api", "global", "2026-01-01T11:00:00+00:00",
                           validation=val1, manifest_entries=entries, required_components=REQ)
    assert e.value.code == "already_active"
    acts2 = G.activate_release(acts, rel2, "api", "global", "2026-01-02T10:00:00+00:00",
                               validation=val2, manifest_entries=entries, required_components=REQ)
    assert acts2[0]["status"] == "completed" and acts2[0]["deactivated_at"] is not None
    assert sum(a["status"] == "active" for a in acts2) == 1
    assert acts2[-1]["release_ref"] == "R2"
    # release statuses remain validated; active is derived from activation
    assert rel1["status"] == "validated" and rel2["status"] == "validated"
    # rollback is new activation; history retained
    acts3 = G.activate_release(acts2, rel1, "api", "global", "2026-01-03T10:00:00+00:00",
                               validation=val1, manifest_entries=entries, required_components=REQ)
    assert len(acts3) == 3 and acts3[-1]["release_ref"] == "R1"
    assert [a["status"] for a in acts3] == ["completed", "failed" if False else "completed", "active"]
    # multiple active invariant guard
    bad_acts = [dict(acts[0]), dict(acts[0], activation_id="act-extra", id="act-extra")]
    with pytest.raises(G.GuardError) as e:
        G.activate_release(bad_acts, rel2, "api", "global", "2026-01-04T10:00:00+00:00",
                           validation=val2, manifest_entries=entries, required_components=REQ)
    assert e.value.code == "multiple_active_releases"


def test_manifest_entry_old_new_status_rule_model():
    # helper-level check of cross-status move policy documented in model constraints
    entries = default_manifest()
    rel_validated = make_release("R1", "rk1", "validated", entries)
    rel_draft = make_release("R2", "rk2", "draft", entries)
    assert rel_validated["status"] != rel_draft["status"]
    # moving entry is represented as old release validated -> rejected by transition guard
    with pytest.raises(G.GuardError) as e:
        G.validate_release_transition(rel_validated["status"], rel_draft["status"])
    assert e.value.code == "invalid_release_transition"
