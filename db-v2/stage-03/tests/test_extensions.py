# -*- coding: utf-8 -*-
"""Typed extensions: owner/applies_to/cardinality/unit/version/archive/duplicate/core-conflict."""
from __future__ import annotations

import pytest
import logical_guards as G
from stage031_helpers import make_extension_definition, make_extension_value

KNOWN = {"cur.plan_component", "adm.seat_allocation"}


def _approved(**over):
    d = make_extension_definition(status="approved", approved_by_decision_ref="DEC-1", **over)
    return d


def test_extension_definition_structural_constraints():
    d = make_extension_definition()
    G.validate_extension_definition(d, allowed_components=KNOWN)
    for field, code in [
        ("owner_scope", "missing_extension_owner_scope"),
        ("cardinality", "missing_extension_cardinality"),
        ("applies_to", "missing_extension_applies_to"),
    ]:
        bad = dict(d)
        bad.pop(field)
        with pytest.raises(G.GuardError) as e:
            G.validate_extension_definition(bad, allowed_components=KNOWN)
        assert e.value.code == code, (field, e.value.code)
    with pytest.raises(G.GuardError) as e:
        G.validate_extension_definition(dict(d, cardinality="2..5"), allowed_components=KNOWN)
    assert e.value.code == "invalid_extension_cardinality"
    with pytest.raises(G.GuardError) as e:
        G.validate_extension_definition(dict(d, owner_scope="organization:"), allowed_components=KNOWN)
    assert e.value.code == "invalid_owner_scope"
    with pytest.raises(G.GuardError) as e:
        G.validate_extension_definition(dict(d, applies_to="no.such_component"), allowed_components=KNOWN)
    assert e.value.code == "invalid_applies_to"
    with pytest.raises(G.GuardError) as e:
        G.validate_extension_definition(dict(d, applies_to="not a component"), allowed_components=KNOWN)
    assert e.value.code == "invalid_applies_to"


def test_extension_definition_core_conflict_and_reserved_names():
    d = make_extension_definition()
    with pytest.raises(G.GuardError) as e:
        G.validate_extension_definition(dict(d, core_conflict=True), allowed_components=KNOWN)
    assert e.value.code == "core_conflict"
    with pytest.raises(G.GuardError) as e2:
        G.validate_extension_definition(dict(d, extension_key="status"), allowed_components=KNOWN)
    assert e2.value.code == "core_conflict"


def test_extension_definition_property_type_unit_policy():
    d = make_extension_definition()
    with pytest.raises(G.GuardError) as e:
        G.validate_extension_definition(dict(d, conceptual_type=None), allowed_components=KNOWN)
    assert e.value.code == "missing_conceptual_type"
    with pytest.raises(G.GuardError) as e2:
        G.validate_extension_definition(dict(d, conceptual_type="quantity", unit=None, unit_policy=None), allowed_components=KNOWN)
    assert e2.value.code == "missing_extension_unit"
    with pytest.raises(G.GuardError) as e3:
        G.validate_extension_definition(dict(d, conceptual_type="quantity", unit="hours", unit_policy=None), allowed_components=KNOWN)
    assert e3.value.code == "missing_extension_unit_policy"
    with pytest.raises(G.GuardError) as e4:
        G.validate_extension_definition(dict(d, conceptual_type="bogus_type"), allowed_components=KNOWN)
    assert e4.value.code == "unsupported_conceptual_type"


def test_extension_definition_approval_archive_and_digest():
    d = make_extension_definition(status="approved", approved_by_decision_ref=None)
    with pytest.raises(G.GuardError) as e:
        G.validate_extension_definition(d, allowed_components=KNOWN)
    assert e.value.code == "missing_decision"
    arch = make_extension_definition(status="archived")
    with pytest.raises(G.GuardError) as e2:
        G.validate_extension_definition(arch, allowed_components=KNOWN)
    assert e2.value.code == "missing_archive_decision"
    arch_ok = make_extension_definition(status="archived", archived_by_decision_ref="DEC-A")
    G.validate_extension_definition(arch_ok, allowed_components=KNOWN)
    bad_digest = make_extension_definition(canonical_payload_digest="0" * 64)
    with pytest.raises(G.GuardError) as e3:
        G.validate_extension_definition(bad_digest, allowed_components=KNOWN)
    assert e3.value.code == "extension_digest_mismatch"
    no_digest = make_extension_definition()
    no_digest.pop("canonical_payload_digest")
    with pytest.raises(G.GuardError) as e4:
        G.validate_extension_definition(no_digest, allowed_components=KNOWN)
    assert e4.value.code == "missing_canonical_payload_digest"


def test_extension_definition_duplicate_key_version_replay_or_conflict():
    existing = [_approved()]
    replay = _approved()
    res = G.validate_extension_definition(replay, existing_definitions=existing, allowed_components=KNOWN)
    assert res["_idempotency_outcome"] == "replay"
    changed = _approved(definition="Different semantic definition")
    with pytest.raises(G.GuardError) as e:
        G.validate_extension_definition(changed, existing_definitions=existing, allowed_components=KNOWN)
    assert e.value.code == "duplicate_extension_version"
    # new version allowed
    new_version = _approved(version="2", definition="Different semantic definition")
    assert G.validate_extension_definition(new_version, existing_definitions=existing, allowed_components=KNOWN)["_idempotency_outcome"] == "new"


def test_typed_extension_value_structural_type_unit_owner():
    d = _approved()
    v = make_extension_value()
    G.validate_typed_extension_value(v, d, allowed_components=KNOWN)
    with pytest.raises(G.GuardError) as e:
        G.validate_typed_extension_value(make_extension_value(owner_component="adm.seat_allocation"), d, allowed_components=KNOWN)
    assert e.value.code == "owner_component_mismatch"
    with pytest.raises(G.GuardError) as e2:
        G.validate_typed_extension_value(make_extension_value(value_text="12", value_integer=None), d, allowed_components=KNOWN)
    assert e2.value.code == "type_mismatch"
    with pytest.raises(G.GuardError) as e3:
        G.validate_typed_extension_value(make_extension_value(unit=None), d, allowed_components=KNOWN)
    assert e3.value.code == "missing_unit"
    with pytest.raises(G.GuardError) as e4:
        G.validate_typed_extension_value(make_extension_value(unit="days"), d, allowed_components=KNOWN)
    assert e4.value.code == "unit_mismatch"
    with pytest.raises(G.GuardError) as e5:
        G.validate_typed_extension_value(make_extension_value(value_integer=1, value_text="x"), d, allowed_components=KNOWN)
    assert e5.value.code == "invalid_typed_value"
    with pytest.raises(G.GuardError) as e6:
        G.validate_typed_extension_value(make_extension_value(decision_ref=None), d, allowed_components=KNOWN)
    assert e6.value.code == "missing_decision"
    with pytest.raises(G.GuardError) as e7:
        G.validate_typed_extension_value(make_extension_value(valid_period=None), d, allowed_components=KNOWN)
    assert e7.value.code == "missing_valid_period"


def test_typed_extension_value_definition_state_and_version_ref():
    d = _approved()
    v = make_extension_value()
    with pytest.raises(G.GuardError) as e:
        G.validate_typed_extension_value(v, make_extension_definition(status="proposed"), allowed_components=KNOWN)
    assert e.value.code == "unapproved_definition"
    archived = make_extension_definition(status="archived", archived_by_decision_ref="DEC-A")
    with pytest.raises(G.GuardError) as e2:
        G.validate_typed_extension_value(v, archived, allowed_components=KNOWN)
    assert e2.value.code == "archived_definition"
    with pytest.raises(G.GuardError) as e3:
        G.validate_typed_extension_value(make_extension_value(extension_definition_ref="OTHER"), d, allowed_components=KNOWN)
    assert e3.value.code == "missing_extension_owner"


def test_typed_extension_value_cardinality_and_duplicates():
    d = _approved(cardinality="1")
    v1 = make_extension_value()
    with pytest.raises(G.GuardError) as e:
        G.validate_typed_extension_value(make_extension_value(id="EV2", value_integer=13), d,
                                         existing_values=[v1], allowed_components=KNOWN)
    assert e.value.code == "cardinality_violation"
    # superseding new version replaces old value
    v2 = make_extension_value(id="EV2", value_integer=13, supersedes_value_ref="EV1")
    G.validate_typed_extension_value(v2, d, existing_values=[v1], allowed_components=KNOWN)
    # multi-valued allows second active value
    multi = _approved(cardinality="0..*")
    G.validate_typed_extension_value(make_extension_value(id="EV2", value_integer=13), multi,
                                     existing_values=[v1], allowed_components=KNOWN)
    # identical active value id/status duplicate rejected
    with pytest.raises(G.GuardError) as e2:
        G.validate_typed_extension_value(make_extension_value(id="EV1"), multi,
                                         existing_values=[v1], allowed_components=KNOWN)
    assert e2.value.code == "duplicate_extension_value"
