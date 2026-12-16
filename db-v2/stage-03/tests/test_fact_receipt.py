# -*- coding: utf-8 -*-
"""Defect B: accepted_fact receipt uses canonical refs + digest; no stored accepted_value (10 scenarios)."""
from __future__ import annotations

import pytest
import logical_guards as G
from stage031_helpers import make_receipt, make_receipt_command


def reader_for(value=699000):
    return lambda target, version: value


def test_01_command_and_receipt_valid_with_canonical_reader():
    cmd = make_receipt_command()
    G.validate_fact_acceptance(cmd, canonical_reader=reader_for())
    receipt = make_receipt()
    assert "accepted_value" not in receipt
    G.validate_accepted_fact_receipt(receipt, canonical_reader=reader_for())
    assert receipt["value_digest"] == G.canonical_value_digest(699000)


def test_02_receipt_rejects_stored_independent_accepted_value():
    receipt = make_receipt()
    receipt["accepted_value"] = 699000
    with pytest.raises(G.GuardError) as e:
        G.validate_accepted_fact_receipt(receipt, canonical_reader=reader_for())
    assert e.value.code == "stored_independent_value_forbidden"
    # rejected even when value would match digest
    receipt2 = make_receipt(accepted_value=699000)
    with pytest.raises(G.GuardError) as e2:
        G.validate_accepted_fact_receipt(receipt2)
    assert e2.value.code == "stored_independent_value_forbidden"


def test_03_receipt_requires_canonical_target_and_version_refs():
    base = make_receipt()
    for fld in ("canonical_target_ref", "canonical_version_ref", "predicate", "value_type",
                "schema_version", "canonicalization_version"):
        r = dict(base)
        r.pop(fld)
        with pytest.raises(G.GuardError) as e:
            G.validate_accepted_fact_receipt(r)
        assert e.value.code == f"missing_receipt_{fld}"


def test_04_receipt_requires_sha256_digest_schema_and_provenance():
    base = make_receipt()
    with pytest.raises(G.GuardError) as e:
        G.validate_accepted_fact_receipt(dict(base, value_digest="not-a-digest"))
    assert e.value.code == "invalid_value_digest"
    with pytest.raises(G.GuardError) as e:
        G.validate_accepted_fact_receipt(dict(base, decision_ref=None))
    assert e.value.code == "missing_receipt_decision_ref"
    with pytest.raises(G.GuardError) as e:
        G.validate_accepted_fact_receipt(dict(base, claim_refs=[]))
    assert e.value.code == "missing_claims"
    with pytest.raises(G.GuardError) as e:
        G.validate_accepted_fact_receipt(dict(base, scope_refs=[]))
    assert e.value.code == "missing_scope"
    with pytest.raises(G.GuardError) as e:
        G.validate_accepted_fact_receipt(dict(base, valid_period=None))
    assert e.value.code == "missing_valid_period"


def test_05_receipt_digest_verified_against_canonical_version_reader():
    receipt = make_receipt(value=699000)
    # canonical version reader returns different value -> mismatch
    with pytest.raises(G.GuardError) as e:
        G.validate_accepted_fact_receipt(receipt, canonical_reader=lambda t, v: 720000)
    assert e.value.code == "canonical_value_mismatch"
    # missing canonical version -> explicit error
    with pytest.raises(G.GuardError) as e:
        G.validate_accepted_fact_receipt(receipt, canonical_reader=lambda t, v: None)
    assert e.value.code == "canonical_version_missing"
    # matching canonical version succeeds
    G.validate_accepted_fact_receipt(receipt, canonical_reader=lambda t, v: 699000)


def test_06_command_digest_mismatch_rejected():
    cmd = make_receipt_command(value=699000)
    with pytest.raises(G.GuardError) as e:
        G.validate_fact_acceptance(dict(cmd, value_digest=G.canonical_value_digest(720000)))
    assert e.value.code == "value_digest_mismatch"
    with pytest.raises(G.GuardError) as e:
        G.validate_fact_acceptance(dict(cmd, accepted_value=720000))
    assert e.value.code == "value_digest_mismatch"


def test_07_command_requires_canonical_refs_and_input_value():
    cmd = make_receipt_command()
    for fld in ("canonical_target_ref", "canonical_version_ref"):
        bad = dict(cmd)
        bad.pop(fld)
        with pytest.raises(G.GuardError) as e:
            G.validate_fact_acceptance(bad)
        assert e.value.code == "missing_canonical_refs"
    bad2 = dict(cmd)
    bad2.pop("accepted_value")
    with pytest.raises(G.GuardError) as e:
        G.validate_fact_acceptance(bad2)
    assert e.value.code == "missing_accepted_value"


def test_08_command_canonical_reader_detects_input_divergence():
    cmd = make_receipt_command(value=699000)
    with pytest.raises(G.GuardError) as e:
        G.validate_fact_acceptance(cmd, canonical_reader=lambda t, v: 720000)
    assert e.value.code == "canonical_value_mismatch"
    G.validate_fact_acceptance(cmd, canonical_reader=lambda t, v: 699000)


def test_09_canonical_serialization_deterministic_and_type_aware():
    a = G.canonical_value_digest({"b": 2, "a": 1})
    b = G.canonical_value_digest({"a": 1, "b": 2})
    assert a == b
    assert G.canonical_value_digest(True) != G.canonical_value_digest(1)
    assert G.canonical_value_digest(1) != G.canonical_value_digest(1.0)
    assert len(a) == 64


def test_10_receipt_replay_is_derived_not_copy():
    receipt = make_receipt(value=699000)
    checked = G.validate_accepted_fact_receipt(receipt, canonical_version_digest=G.canonical_value_digest(699000))
    assert "accepted_value" not in checked
    assert checked["canonical_target_ref"] == "adm.tuition_statement:1"
    assert checked["canonical_version_ref"] == "v1"
    assert checked["value_digest"] == G.canonical_value_digest(699000)
    # retro correction to a new canonical version uses new ref and new digest; old receipt untouched
    new_digest = G.canonical_value_digest(720000)
    receipt2 = make_receipt(id="F2", value=720000, canonical_version_ref="v2")
    assert receipt2["value_digest"] == new_digest
    assert receipt["value_digest"] != receipt2["value_digest"]
    assert receipt["canonical_version_ref"] == "v1"
