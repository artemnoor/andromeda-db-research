# -*- coding: utf-8 -*-
"""Shared builders for Stage 03.1 guard tests."""
from __future__ import annotations

import hashlib
import json

import logical_guards as G


def sha(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def explicit(value):
    return {"kind": "explicit", "value": value}


def scope(org="ORG-A", module="admission", obj="P1", release="R1", status="published"):
    return {
        "organization": explicit(org),
        "module": explicit(module),
        "object": explicit(obj),
        "release": explicit(release),
        "status": explicit(status),
    }


def identity(actor_ref="actor-1", roles=("reader",), authorization_version="1", source="server_session"):
    return {
        "source": source,
        "actor_ref": actor_ref,
        "roles": list(roles),
        "authorization_version": authorization_version,
    }


def make_grant(grant_id="G1", permission="read", role_ref="reader", actor_ref=None,
               grant_scope=None, status="active",
               valid_from="2026-01-01T00:00:00+00:00", valid_to="2026-07-01T00:00:00+00:00",
               authorization_version="1", **over):
    g = {
        "id": grant_id,
        "status": status,
        "permission": permission,
        "role_ref": role_ref,
        "scope": grant_scope if grant_scope is not None else scope(),
        "valid_period": {"start": valid_from, "end": valid_to,
                         "open_start": False, "open_end": False},
        "authorization_version": authorization_version,
        "decision_ref": "DEC-1",
        "granted_by_ref": "admin-1",
    }
    if actor_ref is not None:
        g["actor_ref"] = actor_ref
    g.update(over)
    return g


def make_request(operation="read", req_scope=None, ident=None, now="2026-03-01T00:00:00+00:00", **over):
    r = {
        "operation": operation,
        "scope": req_scope if req_scope is not None else scope(),
        "server_identity": ident if ident is not None else identity(),
        "now": now,
    }
    r.update(over)
    return r


def make_proof(proof_id="P1", proof_status="complete", **over):
    p = {
        "id": proof_id,
        "proof_status": proof_status,
        "scope": {"campaign_ref": "C1", "target_refs": ["P1"], "as_of": "2026-06-01"},
        "source_ref": "prv.source:SRC1",
        "document_edition_ref": "prv.document_edition:ED1",
        "corpus_ref": "CORPUS-C1-2026",
        "corpus_checksum": sha("corpus-C1-2026"),
        "method": "full_enumeration",
        "method_version": "v1",
        "exclusions": [],
        "review_ref": "gov.editorial_review:REV1",
        "reviewed_at": "2026-05-31T00:00:00+00:00",
        "decision_ref": "gov.editorial_decision:DEC1",
        "confirmed_at": "2026-06-01T00:00:00+00:00",
        "invalidation_policy": "new_edition_or_corpus_change",
        "valid_until": "2026-12-31T00:00:00+00:00",
        "invalidated_at": None,
        "superseded_by_ref": None,
        "contradiction_refs": [],
        "missing_targets": [],
        "reason": None,
    }
    if proof_status == "partial":
        p["missing_targets"] = ["P2"]
    elif proof_status in ("unknown", "not_applicable"):
        p["reason"] = "test reason"
    elif proof_status == "contradictory":
        p["contradiction_refs"] = ["CONF-1"]
    elif proof_status == "superseded":
        p["superseded_by_ref"] = "P2"
    elif proof_status == "expired":
        p["valid_until"] = "2026-06-15T00:00:00+00:00"
        p["invalidated_at"] = "2026-06-10T00:00:00+00:00"
    p.update(over)
    return p


def make_exact_v3(proof=None, **over):
    proof = proof if proof is not None else make_proof()
    result = {
        "query_kind": "sum_dedicated_allocations",
        "query_targets": ["P1"],
        "aggregation_status": "exact",
        "value": 60,
        "completeness": "complete",
        "union_completeness": "complete",
        "coverage_completeness": "complete",
        "missing_targets": [],
        "context": {"campaign_ref": "C1", "as_of": "2026-06-01"},
        "rule_version": "seat-aggregation-v3",
        "computed_at": "2026-06-02T00:00:00+00:00",
        "completeness_proof_ref": proof["id"],
        "completeness_proof_digest": G.completeness_proof_digest(proof),
        "corpus_checksum": proof["corpus_checksum"],
        "completeness_proof": proof,
    }
    result.update(over)
    return result


def make_manifest_entry(component_id="core.organization", row_ref="org-1", content_digest=None,
                        scope_org_ref="ORG-A", schema="v1", required=True, references=None, **over):
    e = {
        "component_id": component_id,
        "row_version_ref": row_ref,
        "scope_org_ref": scope_org_ref,
        "content_digest": content_digest or sha(f"{component_id}:{row_ref}"),
        "entry_schema_version": schema,
        "required": required,
        "references": references or [],
    }
    e.update(over)
    return e


def default_manifest(scope_org_ref="ORG-A"):
    return [
        make_manifest_entry("core.organization", "org-1", scope_org_ref=scope_org_ref),
        make_manifest_entry("adm.seat_allocation", "alloc-1", scope_org_ref=scope_org_ref,
                            references=[{"component_id": "core.organization", "row_version_ref": "org-1"}]),
    ]


def make_release(rid="R1", key="rk1", status="validated", entries=None, scope_org_ref="ORG-A", **over):
    entries = entries if entries is not None else default_manifest(scope_org_ref)
    rel = {
        "id": rid,
        "release_key": key,
        "scope_org_ref": scope_org_ref,
        "manifest_digest": G.manifest_digest(entries),
        "source_bundle_digest": None,
        "supersedes_release_ref": None,
        "status": status,
        "created_at": "2026-01-01T00:00:00+00:00",
    }
    rel.update(over)
    return rel


def make_validation(release, entries=None, required_components=("core.organization",), status="passed",
                    vid=None, **over):
    entries = entries if entries is not None else default_manifest(release.get("scope_org_ref", "ORG-A"))
    req = list(required_components)
    v = {
        "id": vid or f"val-{release['id']}",
        "release_ref": release["id"],
        "manifest_digest": release["manifest_digest"],
        "validation_status": status,
        "validator_version": "validator-v1",
        "manifest_entry_count": len(entries),
        "required_component_count": len(req),
        "checks": [{"code": "manifest_digest", "status": "ok"},
                   {"code": "required_components", "status": "ok" if status == "passed" else "failed"},
                   {"code": "reference_closure", "status": "ok"}],
        "errors": [] if status == "passed" else ["manifest_incomplete"],
        "validated_at": "2026-01-01T09:00:00+00:00",
        "actor_ref": "validator-1",
        "decision_ref": "DEC-VAL-1",
        "revoked_at": None,
    }
    v.update(over)
    return v


def make_receipt_command(value=699000, **over):
    cmd = {
        "subject_ref": "adm.tuition_statement:1",
        "predicate": "price",
        "accepted_value": value,
        "value_digest": G.canonical_value_digest(value),
        "value_type": "money",
        "schema_version": "v1",
        "canonicalization_version": "canon-v1",
        "canonical_target_ref": "adm.tuition_statement:1",
        "canonical_version_ref": "v1",
        "claim_refs": ["C1"],
        "scope_refs": ["S1"],
        "decision_ref": "D1",
        "valid_period": {"start": "2026-01-01", "end": "2027-01-01"},
    }
    cmd.update(over)
    return cmd


def make_receipt(value=699000, **over):
    r = {
        "id": "F1",
        "subject_ref": "adm.tuition_statement:1",
        "predicate": "price",
        "value_digest": G.canonical_value_digest(value),
        "value_type": "money",
        "schema_version": "v1",
        "canonicalization_version": "canon-v1",
        "canonical_target_ref": "adm.tuition_statement:1",
        "canonical_version_ref": "v1",
        "claim_refs": ["C1"],
        "scope_refs": ["S1"],
        "decision_ref": "D1",
        "valid_period": {"start": "2026-01-01", "end": "2027-01-01"},
        "status": "accepted",
    }
    r.update(over)
    return r


def make_extension_definition(**over):
    d = {
        "id": "D0",
        "extension_key": "plan_hours",
        "extension_kind": "property",
        "definition": "Hours per plan component",
        "conceptual_type": "integer",
        "applies_to": "cur.plan_component",
        "owner_scope": "global",
        "cardinality": "1",
        "unit": "hours",
        "unit_policy": "fixed",
        "core_conflict": False,
        "version": "1",
        "status": "proposed",
        "approved_by_decision_ref": None,
    }
    d.update(over)
    d["canonical_payload_digest"] = G.extension_definition_digest(d)
    if "canonical_payload_digest" in over:
        d["canonical_payload_digest"] = over["canonical_payload_digest"]
    return d


def make_extension_value(**over):
    v = {
        "id": "EV1",
        "extension_definition_ref": "D0",
        "owner_component": "cur.plan_component",
        "owner_row_ref": "cur.plan_component:1",
        "decision_ref": "DEC-EXT-1",
        "valid_period": {"start": "2026-01-01", "end": "2027-01-01"},
        "status": "accepted",
        "value_integer": 12,
        "unit": "hours",
    }
    v.update(over)
    return v
