# -*- coding: utf-8 -*-
"""Executable Stage 03 logical guards for contract-level validation and mutation tests.

These are NOT the final PostgreSQL implementation and not a replacement for
Stage 02 reference engines (place_aggregation.py, requirement_engine.py,
temporal_identity.py). They encode the Stage 03 logical contract invariants
that must reject forbidden states; mutation tests mutate these guards to prove
the tests detect removed checks.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Iterable

ALLOWED_QUERY_KINDS = {
    "pool_capacity", "accessible_competition_capacity", "dedicated_allocation",
    "sum_dedicated_allocations", "aggregate_capacity", "observed_enrollment", "single_allocation",
}
ALLOWED_AGGREGATE_STATUSES = {
    "exact", "partial_lower_bound", "indeterminate", "conflict", "unknown",
    "not_applicable", "invalid_context",
}
ALLOWED_REPRESENTATIONS = {
    "canonical_relation", "relationship_relation", "value_object", "typed_nested_value",
    "vocabulary", "specialized_structure", "observation", "assertion", "event",
    "derived_view", "external_reference", "optional_extension", "deferred_component",
}
ALLOWED_IDENTITY_MATCH_STATUSES = {"proposed", "confirmed", "rejected", "unmerged"}
ALLOWED_IDENTITY_CHANGES = {"merge", "split", "unmerge", "rename", "recode", "transfer"}
ALLOWED_EXTENSION_KINDS = {"entity_type", "relation_type", "property", "reference_value",
                           "taxonomy", "source_type", "resource_type"}


class GuardError(ValueError):
    def __init__(self, code: str, message: str = ""):
        self.code = code
        super().__init__(f"{code}: {message}" if message else code)


def _fail(code: str, message: str = ""):
    raise GuardError(code, message)


def _parse_date(v: Any, field: str = "date") -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        try:
            return date.fromisoformat(v)
        except ValueError:
            _fail(f"invalid_{field}", f"{v!r} is not ISO date")
    _fail(f"invalid_{field}", repr(v))
    return None  # unreachable


def _parse_dt(v: Any, field: str = "datetime") -> datetime:
    if isinstance(v, datetime):
        dt = v
    elif isinstance(v, str):
        s = v.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            _fail(f"invalid_{field}", f"{v!r} is not ISO datetime")
    else:
        _fail(f"invalid_{field}", repr(v))
        dt = None
    if dt.tzinfo is None:
        _fail(f"naive_{field}", "timezone-aware datetime required")
    return dt.astimezone(timezone.utc)


# --- Seat aggregation contract guards -------------------------------------
def validate_seat_query(query: dict) -> dict:
    if not isinstance(query, dict):
        _fail("invalid_query", "query must be object")
    query_kind = query.get("query_kind")
    if "query_kind" not in query or query_kind is None or (isinstance(query_kind, str) and not query_kind.strip()):
        _fail("missing_query_kind", "query_kind is mandatory; no default allowed")
    if not isinstance(query_kind, str) or query_kind not in ALLOWED_QUERY_KINDS:
        _fail("unsupported_query_kind", repr(query_kind))
    targets = query.get("target_ids")
    if targets is None:
        targets = query.get("query_targets")
    if not isinstance(targets, list) or len(targets) == 0:
        _fail("missing_query_targets", "target_ids/query_targets must be non-empty list")
    ctx = query.get("context")
    if ctx is None:
        ctx = query.get("query_context")
    if ctx is None:
        ctx = {}
    if not isinstance(ctx, dict):
        _fail("invalid_context", "context must be object")
    campaign = ctx.get("campaign_ref", query.get("campaign_ref"))
    if campaign in (None, "", "unknown") or "unknown" in str(campaign).strip().lower() and len(str(campaign)) < 16:
        _fail("missing_query_context:campaign_ref", "known campaign_ref required")
    as_of = ctx.get("as_of", query.get("as_of"))
    if as_of in (None, "", "unknown"):
        _fail("missing_query_context:as_of", "valid as_of required")
    _parse_date(as_of, "query_context:as_of")
    return {"query_kind": query_kind, "targets": targets, "context": ctx}


def validate_seat_aggregate_result(result: dict) -> dict:
    if not isinstance(result, dict):
        _fail("invalid_aggregate_result", "result must be object")
    query_kind = result.get("query_kind")
    if not query_kind:
        _fail("missing_query_kind", "stored aggregate must carry query_kind")
    if query_kind not in ALLOWED_QUERY_KINDS:
        _fail("unsupported_query_kind", repr(query_kind))
    status = result.get("aggregation_status")
    if status not in ALLOWED_AGGREGATE_STATUSES:
        _fail("invalid_aggregation_status", repr(status))
    ctx = result.get("context") or result.get("query_context") or {}
    if not isinstance(ctx, dict):
        _fail("invalid_context", "context must be object")
    campaign = ctx.get("campaign_ref") or result.get("campaign_ref")
    as_of = ctx.get("as_of") or result.get("as_of")
    if status == "exact":
        if campaign in (None, "", "unknown"):
            _fail("exact_without_context", "exact requires known campaign_ref")
        if as_of in (None, "", "unknown"):
            _fail("exact_without_context", "exact requires valid as_of")
        _parse_date(as_of, "query_context:as_of")
        if result.get("completeness") != "complete":
            _fail("exact_without_complete", "exact requires completeness=complete")
        if result.get("union_completeness") != "complete":
            _fail("exact_without_union_completeness", "exact requires union_completeness=complete")
        if result.get("coverage_completeness") != "complete":
            _fail("exact_without_coverage_completeness", "exact requires coverage_completeness=complete")
        if result.get("missing_targets"):
            _fail("exact_with_missing_targets", "exact cannot have missing_targets")
        value = result.get("value")
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            _fail("exact_invalid_value", "exact value must be non-negative integer")
    else:
        if result.get("value") is not None:
            _fail("value_not_allowed_for_status", f"status {status} must not carry value")
        if status == "partial_lower_bound":
            lb = result.get("lower_bound")
            if not isinstance(lb, int) or isinstance(lb, bool) or lb < 0:
                _fail("missing_lower_bound", "partial_lower_bound requires non-negative lower_bound")
    return result


def validate_relation_symmetry(relation: dict) -> dict:
    """ADM-009 basic structural checks."""
    if not isinstance(relation, dict):
        _fail("invalid_relation", "relation must be object")
    if not relation.get("allocation_a_ref") or not relation.get("allocation_b_ref"):
        _fail("missing_relation_endpoint", "both allocation refs required")
    if relation.get("allocation_a_ref") == relation.get("allocation_b_ref"):
        _fail("self_relation", "relation endpoints must differ")
    kind = relation.get("overlap_kind")
    if kind not in {"disjoint", "partial", "subset", "equal", "unknown"}:
        _fail("invalid_overlap_kind", repr(kind))
    if kind == "subset" and relation.get("subset_direction") not in {"a_subset_b", "b_subset_a"}:
        _fail("missing_subset_direction", "subset requires explicit direction")
    return relation


# --- Identity resolution guards ------------------------------------------
def validate_identity_match(match: dict) -> str:
    if not isinstance(match, dict):
        _fail("invalid_identity_match", "match must be object")
    if not match.get("target_ref") or not match.get("candidate_ref"):
        _fail("missing_identity_refs", "target_ref and candidate_ref required")
    status = match.get("match_status")
    if status not in ALLOWED_IDENTITY_MATCH_STATUSES:
        _fail("invalid_match_status", repr(status))
    if status == "confirmed":
        ev = match.get("evidence_refs")
        if not isinstance(ev, list) or len(ev) == 0:
            _fail("missing_evidence", "confirmed match requires evidence_refs")
        if not match.get("decision_ref"):
            _fail("missing_decision", "confirmed match requires decision_ref")
        if match.get("auto_merged") is True and not match.get("decision_ref"):
            _fail("auto_merge_forbidden", "automatic merge forbidden")
    if status == "proposed":
        # Candidate similarity is not allowed to mutate canonical identity.
        if match.get("mutates_canonical") is True or match.get("auto_merged") is True:
            _fail("proposed_mutates_canonical", "proposed candidate must not change canonical identity")
    return status


def validate_identity_change(change: dict, existing_ids: Iterable[str] | None = None,
                             lineage: dict | None = None) -> dict:
    if not isinstance(change, dict):
        _fail("invalid_identity_change", "change must be object")
    kind = change.get("change_kind")
    if kind not in ALLOWED_IDENTITY_CHANGES:
        _fail("invalid_change_kind", repr(kind))
    sources = change.get("source_refs")
    targets = change.get("target_refs")
    if not isinstance(sources, list) or not sources or not isinstance(targets, list) or not targets:
        _fail("missing_identity_refs", "source_refs and target_refs must be non-empty lists")
    if not change.get("decision_ref"):
        _fail("missing_decision", "identity change requires decision_ref")
    if not change.get("effective_at"):
        _fail("missing_effective_at", "identity change requires effective_at")
    if len(set(sources)) != len(sources):
        _fail("duplicate_source", "source_refs contain duplicates")
    if set(sources) & set(targets):
        _fail("self_or_overlapping_change", "source and target must be disjoint")
    if existing_ids is not None:
        known = set(existing_ids)
        for r in sources + targets:
            if r not in known:
                _fail("unknown_identity_ref", str(r))
    lineage = dict(lineage or {})
    if kind == "merge":
        if len(sources) < 1 or len(targets) != 1:
            _fail("invalid_merge_cardinality", "merge requires >=1 sources and exactly 1 target")
        target = targets[0]
        if target in sources:
            _fail("self_merge", "target cannot be a source")
        for s in sources:
            if s in lineage:
                _fail("already_merged", str(s))
            cur = target
            seen = set()
            while cur in lineage and cur not in seen:
                seen.add(cur)
                cur = lineage[cur]
            if cur in sources:
                _fail("identity_cycle", "merge would create cycle")
        new_lineage = dict(lineage)
        for s in sources:
            new_lineage[s] = target
        change = dict(change)
        change["lineage_after"] = new_lineage
    elif kind == "unmerge":
        if len(targets) != 1:
            _fail("invalid_unmerge_cardinality", "unmerge requires exactly one merged target")
        if not any(v == targets[0] for v in lineage.values()):
            _fail("unmerge_without_merge", "no applied merge to unmerge")
    elif kind == "split":
        if len(sources) != 1 or len(targets) < 2:
            _fail("invalid_split_cardinality", "split requires one source and >=2 targets")
    return change


# --- Temporal guards ------------------------------------------------------
def boundary_state(value: Any, explicit_open: bool = False) -> str:
    if value is None:
        return "open" if explicit_open else "unknown"
    if explicit_open:
        _fail("open_with_value", "explicit open flag cannot carry a value")
    return "known"


def validate_interval(valid_from: Any, valid_to: Any,
                      from_open: bool = False, to_open: bool = False) -> dict:
    state_from = boundary_state(valid_from, from_open)
    state_to = boundary_state(valid_to, to_open)
    if state_from == "known" and state_to == "known":
        d1 = _parse_date(valid_from, "valid_from")
        d2 = _parse_date(valid_to, "valid_to")
        if d1 > d2:
            _fail("invalid_interval", "valid_from > valid_to")
        empty = (d1 == d2)
    else:
        empty = False
    return {"from": state_from, "to": state_to, "empty": empty}


def validate_event_ordering(observed_at: Any = None, recorded_at: Any = None,
                            decided_at: Any = None, published_at: Any = None) -> dict:
    # Empty/missing values are explicit unknown, not replaced by another time.
    vals = {}
    for k, v in (("observed_at", observed_at), ("recorded_at", recorded_at),
                 ("decided_at", decided_at), ("published_at", published_at)):
        if v is not None:
            vals[k] = _parse_dt(v, k)
    if "observed_at" in vals and "recorded_at" in vals and vals["recorded_at"] < vals["observed_at"]:
        _fail("temporal_order_violation", "recorded_at must be >= observed_at")
    if "observed_at" in vals and "decided_at" in vals and vals["decided_at"] < vals["observed_at"]:
        _fail("temporal_order_violation", "decided_at must be >= observed_at")
    if "decided_at" in vals and "published_at" in vals and vals["published_at"] < vals["decided_at"]:
        _fail("temporal_order_violation", "published_at must be >= decided_at")
    return vals


def _period_contains(v: dict, valid_at: date) -> bool:
    vf, vt = v.get("valid_from"), v.get("valid_to")
    if vf is not None and valid_at < _parse_date(vf, "valid_from"):
        return False
    if vt is not None and not (valid_at < _parse_date(vt, "valid_to")):
        return False  # half-open [from, to)
    return True


def bitemporal_value_at(versions: list[dict], valid_at: Any, known_at: Any) -> Any:
    """Select value valid on valid_at given knowledge at known_at.

    versions: [{id, value, valid_from, valid_to, recorded_at, supersedes?}]
    Only recorded_at <= known_at visible; newer version supersedes older if
    both visible; retracted_at <= known_at excluded.
    """
    vday = _parse_date(valid_at, "valid_at")
    known = _parse_dt(known_at, "known_at")
    visible = []
    for v in versions:
        rec = _parse_dt(v.get("recorded_at"), "recorded_at") if v.get("recorded_at") else None
        if rec is None or rec > known:  # no fallback to observed_at/created_at
            continue
        retr = v.get("retracted_at")
        if retr is not None and _parse_dt(retr, "retracted_at") <= known:
            continue
        if _period_contains(v, vday):
            visible.append((rec, v))
    if not visible:
        return None
    visible.sort(key=lambda x: x[0])
    latest_by_id = {v.get("id"): v for _, v in visible}
    superseded = {v.get("supersedes") for _, v in visible if v.get("supersedes")}
    tops = [v for v in latest_by_id.values() if v.get("id") not in superseded]
    values = {str(v.get("value")) for v in tops}
    if len(tops) == 0:
        return None
    if len(values) > 1:
        _fail("contradictory", "multiple active non-superseded values at date")
    return tops[-1].get("value")


# --- Fact acceptance & idempotency ---------------------------------------
def validate_fact_acceptance(fact: dict) -> dict:
    if not isinstance(fact, dict):
        _fail("invalid_fact", "fact must be object")
    if not fact.get("subject_ref") or not fact.get("predicate"):
        _fail("missing_fact_subject", "subject_ref/predicate required")
    claim_refs = fact.get("claim_refs")
    if not isinstance(claim_refs, list) or len(claim_refs) == 0:
        _fail("missing_claims", "accepted fact requires >=1 claim_refs")
    if "accepted_value" not in fact or fact.get("accepted_value") is None:
        _fail("missing_accepted_value", "accepted_value required")
    if not fact.get("decision_ref") and not fact.get("policy_ref"):
        _fail("missing_decision", "accepted fact requires decision_ref or policy_ref")
    if not fact.get("valid_period") and not (fact.get("valid_from") or fact.get("valid_from_open")):
        _fail("missing_valid_period", "valid period required")
    return fact


def idempotency_decide(store: dict, scope: str, key: str, payload_digest: str) -> tuple[str, Any]:
    """Returns (outcome, prior_value_or_None) where outcome in new/replay.

    store: mutable mapping keyed by (scope,key) -> {digest, value}.
    """
    k = (scope, key)
    if k not in store:
        store[k] = {"digest": payload_digest, "value": None}
        return ("new", None)
    if store[k]["digest"] != payload_digest:
        _fail("idempotency_conflict", "same key with different payload digest")
    return ("replay", store[k]["value"])


def idempotency_complete(store: dict, scope: str, key: str, value: Any) -> None:
    k = (scope, key)
    if k not in store:
        _fail("idempotency_unknown", "record not started")
    store[k]["value"] = value


# --- Access / revocation guards ------------------------------------------
def access_allowed(grant: dict, request: dict) -> bool:
    if not isinstance(grant, dict) or not isinstance(request, dict):
        return False
    if grant.get("status") != "active":
        return False
    if not grant.get("permission") or grant.get("permission") != request.get("operation"):
        return False
    scope = request.get("scope") or {}
    for dim in ("organization", "module", "object", "release", "status"):
        gval = grant.get(dim) or (grant.get("scope") or {}).get(dim)
        rval = scope.get(dim)
        if rval is not None and gval is not None and gval != rval:
            return False
        if rval is not None and gval is None and dim == "organization":
            return False
    return True


def filter_visible_rows(grant: dict, rows: Iterable[dict]) -> list[dict]:
    out = []
    for row in rows:
        req = {"operation": "read", "scope": {"organization": row.get("organization"), "release": row.get("release")}}
        if access_allowed(grant, req):
            if row.get("revoked") is True:
                continue
            out.append(row)
    return out


# --- Editorial / extension / release guards ------------------------------
def validate_editorial_base(base_version: Any, current_version: Any) -> bool:
    if base_version is None or current_version is None:
        _fail("missing_base_version", "base and current versions required")
    if str(base_version) != str(current_version):
        _fail("stale_base_version", f"base {base_version} != current {current_version}")
    return True


def validate_extension_definition(defn: dict) -> dict:
    if not isinstance(defn, dict):
        _fail("invalid_extension_definition", "definition must be object")
    for f in ("extension_key", "extension_kind", "definition", "applies_to", "version", "status"):
        if not str(defn.get(f, "")).strip():
            _fail(f"missing_extension_{f}", f"required {f}")
    if defn["extension_kind"] not in ALLOWED_EXTENSION_KINDS:
        _fail("unsupported_extension_kind", repr(defn["extension_kind"]))
    if defn.get("status") not in {"proposed", "approved", "rejected", "archived"}:
        _fail("invalid_extension_status", repr(defn.get("status")))
    if defn["status"] == "approved" and not defn.get("approved_by_decision_ref"):
        _fail("missing_decision", "approved extension requires approved_by_decision_ref")
    if defn["extension_kind"] == "property" and not defn.get("conceptual_type"):
        _fail("missing_conceptual_type", "property extension requires conceptual_type")
    return defn


def validate_typed_extension_value(value: dict, definition: dict) -> dict:
    if not isinstance(value, dict):
        _fail("invalid_extension_value", "value must be object")
    if definition.get("status") != "approved":
        _fail("unapproved_definition", "extension definition must be approved")
    if not value.get("extension_definition_ref") or not value.get("owner_ref"):
        _fail("missing_extension_owner", "extension_definition_ref and owner_ref required")
    typed_cols = ["value_text", "value_integer", "value_decimal", "value_boolean",
                  "value_date", "value_ref", "value_money", "value_interval"]
    present = [c for c in typed_cols if value.get(c) is not None]
    if len(present) != 1:
        _fail("invalid_typed_value", "exactly one typed value column must be set")
    ctype = definition.get("conceptual_type")
    mapping = {"text": "value_text", "integer": "value_integer", "decimal": "value_decimal",
               "boolean": "value_boolean", "date": "value_date", "reference": "value_ref",
               "money": "value_money", "date_interval": "value_interval"}
    if ctype in mapping and present[0] != mapping[ctype]:
        _fail("type_mismatch", f"{present[0]} != {mapping[ctype]}")
    if ctype in ("quantity", "integer", "decimal") and not value.get("unit"):
        _fail("missing_unit", "quantity/decimal extension value requires unit")
    return value


def activate_release(existing_activations: list[dict], release: dict, channel: str, scope: str,
                     now: Any) -> list[dict]:
    """Atomically create a new activation; returns new activation list (history retained)."""
    if not isinstance(release, dict) or release.get("status") not in ("validated", "active"):
        _fail("release_not_validated", "only validated release may be activated")
    if not release.get("manifest_digest"):
        _fail("missing_manifest_digest", "release requires manifest_digest")
    if release.get("manifest_complete") is False:
        _fail("manifest_incomplete", "incomplete release manifest cannot activate")
    now_dt = _parse_dt(now, "activated_at")
    active = [a for a in existing_activations
              if a.get("channel") == channel and a.get("scope") == scope and a.get("status") == "active"]
    if len(active) > 1:
        _fail("multiple_active_releases", "one active per channel/scope violated")
    new_list = []
    for a in existing_activations:
        if a.get("channel") == channel and a.get("scope") == scope and a.get("status") == "active":
            b = dict(a)
            b["status"] = "completed"
            b["deactivated_at"] = now_dt.isoformat()
            new_list.append(b)
        else:
            new_list.append(dict(a))
    new_list.append({
        "activation_id": f"act-{len(existing_activations)+1}",
        "release_ref": release.get("id") or release.get("release_key"),
        "channel": channel, "scope": scope,
        "status": "active", "activated_at": now_dt.isoformat(),
        "manifest_digest": release["manifest_digest"],
    })
    return new_list


def projection_is_fresh(projection: dict, source_digest: str, authorization_version: str) -> bool:
    if projection.get("status") != "fresh":
        return False
    if projection.get("source_digest") != source_digest:
        return False
    if projection.get("authorization_version") != authorization_version:
        return False
    return True
