# -*- coding: utf-8 -*-
"""Executable Stage 03.1 logical guards for contract-level validation and mutation tests.

These are NOT the final PostgreSQL implementation and not a replacement for
Stage 02 reference engines (place_aggregation.py, requirement_engine.py,
temporal_identity.py). They encode the Stage 03.1 logical contracts and
fail-closed invariants that must reject forbidden states. Mutation tests mutate
these guards in an isolated temp copy to prove that tests detect removed checks.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

ALLOWED_QUERY_KINDS = {
    "pool_capacity", "accessible_competition_capacity", "dedicated_allocation",
    "sum_dedicated_allocations", "aggregate_capacity", "observed_enrollment", "single_allocation",
}
ALLOWED_AGGREGATE_STATUSES = {
    "exact", "partial_lower_bound", "indeterminate", "conflict", "unknown",
    "not_applicable", "invalid_context",
}
ALLOWED_RULE_VERSIONS = {"seat-aggregation-v2", "seat-aggregation-v3"}
COMPLETENESS_PROOF_STATUSES = {
    "complete", "partial", "unknown", "contradictory", "expired", "superseded", "not_applicable",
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
ALLOWED_EXTENSION_CARDINALITIES = {"1", "0..1", "1..*", "0..*"}
ALLOWED_EXTENSION_TYPES = {
    "text", "integer", "decimal", "boolean", "date", "reference", "money",
    "date_interval", "quantity", "workload",
}
ALLOWED_RELEASE_STATUSES = {"draft", "validated", "archived", "retracted"}
RELEASE_CONTENT_FIELDS = {
    "release_key", "scope_org_ref", "created_at", "manifest_digest",
    "source_bundle_digest", "supersedes_release_ref",
}
RELEASE_TRANSITIONS = {
    "draft": {"validated"},
    "validated": {"archived", "retracted"},
    "archived": {"retracted"},
    "retracted": set(),
}
LONG_IDEMPOTENCY_STATES = {
    "received", "in_progress", "completed", "failed_retryable",
    "failed_terminal", "conflict",
}
LONG_IDEMPOTENCY_TRANSITIONS = {
    ("received", "start"): "in_progress",
    ("received", "conflict"): "conflict",
    ("in_progress", "complete"): "completed",
    ("in_progress", "retryable_fail"): "failed_retryable",
    ("in_progress", "terminal_fail"): "failed_terminal",
    ("in_progress", "conflict"): "conflict",
    ("failed_retryable", "start"): "in_progress",
    ("failed_retryable", "abandon"): "failed_terminal",
}
SCOPE_DIMENSIONS = ("organization", "module", "object", "release", "status")
SCOPE_KINDS = {"explicit", "unrestricted", "not_applicable", "unknown", "omitted"}
DENIED_ROW_STATUSES = {
    "revoked", "deleted", "expired", "retracted", "withdrawn", "draft",
    "rejected", "unknown", "archived", "cancelled", "disputed",
}
CORE_RESERVED_NAMES = {
    "id", "status", "valid_from", "valid_to", "recorded_at", "organization_ref",
    "program_ref", "direction_ref", "campaign_ref", "release_ref",
}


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
            return date.fromisoformat(v[:10])
        except ValueError:
            _fail(f"invalid_{field}", f"{v!r} is not ISO date")
    _fail(f"invalid_{field}", repr(v))
    return None  # unreachable


def _parse_dt(v: Any, field: str = "datetime") -> datetime:
    if isinstance(v, datetime):
        dt = v
    elif isinstance(v, str):
        s = v.strip().replace("Z", "+00:00")
        try:
            if len(s) == 10 and s[4] == "-" and s[7] == "-":
                d = date.fromisoformat(s)
                dt = datetime.combine(d, time.min, tzinfo=timezone.utc)
            else:
                dt = datetime.fromisoformat(s)
        except ValueError:
            _fail(f"invalid_{field}", f"{v!r} is not ISO datetime")
    else:
        _fail(f"invalid_{field}", repr(v))
        dt = None
    if dt is None or dt.tzinfo is None or dt.utcoffset() is None:
        _fail(f"naive_{field}", "timezone-aware datetime required")
    return dt.astimezone(timezone.utc)


def _nonempty_str(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _is_sha256(v: Any) -> bool:
    return isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v.strip()) is not None


def _canonical_json(value: Any) -> str:
    def _norm(x: Any) -> Any:
        if isinstance(x, datetime):
            if x.tzinfo is None:
                _fail("naive_datetime_in_digest", repr(x))
            return {"$datetime": x.astimezone(timezone.utc).isoformat()}
        if isinstance(x, date):
            return {"$date": x.isoformat()}
        if isinstance(x, dict):
            return {str(k): _norm(v) for k, v in sorted(x.items(), key=lambda kv: str(kv[0]))}
        if isinstance(x, (list, tuple)):
            return [_norm(v) for v in x]
        if isinstance(x, bool) or x is None or isinstance(x, (int, str)):
            return x
        if isinstance(x, float):
            return {"$decimal": format(x, ".15g")}
        return {"$opaque": str(x)}
    return json.dumps(_norm(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def canonical_value_digest(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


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
    if campaign in (None, "", "unknown") or (isinstance(campaign, str) and campaign.strip().lower() in {"unknown", "not_stated", "?"}) or (isinstance(campaign, str) and "unknown" in campaign.strip().lower() and len(campaign.strip()) < 16):
        _fail("missing_query_context:campaign_ref", "known campaign_ref required")
    as_of = ctx.get("as_of", query.get("as_of"))
    if as_of in (None, "", "unknown"):
        _fail("missing_query_context:as_of", "valid as_of required")
    _parse_date(as_of, "query_context:as_of")
    return {"query_kind": query_kind, "targets": targets, "context": ctx}


def _proof_eval_time(result: dict, now: Any) -> datetime:
    if now is not None:
        return _parse_dt(now, "now")
    if result.get("computed_at") is not None:
        return _parse_dt(result.get("computed_at"), "computed_at")
    as_of = (result.get("context") or {}).get("as_of") or result.get("as_of")
    d = _parse_date(as_of, "query_context:as_of")
    # validity date as_of includes the whole calendar day; proof confirmed during
    # that day is fresh, anything after the day is not.
    return datetime.combine(d + timedelta(days=1), time.min, tzinfo=timezone.utc)


def validate_completeness_proof(proof: dict, *, now: Any = None, expected_scope: dict | None = None) -> dict:
    if not isinstance(proof, dict):
        _fail("invalid_completeness_proof", "proof must be object")
    status = proof.get("proof_status")
    if status not in COMPLETENESS_PROOF_STATUSES:
        _fail("invalid_proof_status", repr(status))
    for fld in ("id", "source_ref", "document_edition_ref", "corpus_ref", "method",
                "method_version", "review_ref", "decision_ref", "invalidation_policy"):
        if not _nonempty_str(proof.get(fld)):
            _fail(f"missing_proof_{fld}", f"required {fld}")
    scope = proof.get("scope")
    if not isinstance(scope, dict) or not scope:
        _fail("missing_proof_scope", "scope object required")
    if not _nonempty_str(scope.get("campaign_ref")):
        _fail("missing_proof_scope", "scope.campaign_ref required")
    targets = scope.get("target_refs")
    if not isinstance(targets, list) or not targets or not all(_nonempty_str(t) for t in targets):
        _fail("missing_proof_scope", "scope.target_refs non-empty list required")
    if scope.get("as_of") is None:
        _fail("missing_proof_scope", "scope.as_of required")
    _parse_date(scope.get("as_of"), "proof_scope:as_of")
    checksum = proof.get("corpus_checksum")
    if not _is_sha256(checksum):
        _fail("missing_proof_corpus_checksum", "corpus_checksum must be lowercase sha256 hex")
    exclusions = proof.get("exclusions")
    if not isinstance(exclusions, list):
        _fail("missing_proof_exclusions", "exclusions must be an explicit list (empty means none)")
    for i, ex in enumerate(exclusions):
        if not isinstance(ex, dict):
            _fail("invalid_proof_exclusion", f"exclusion {i} must be object")
        for fld in ("item_ref", "reason", "decision_ref"):
            if not _nonempty_str(ex.get(fld)):
                _fail("invalid_proof_exclusion", f"exclusion {i} missing {fld}")
        if ex.get("accepted") is False:
            _fail("invalid_proof_exclusion", f"exclusion {i} unaccepted")
    reviewed_at = _parse_dt(proof.get("reviewed_at"), "proof_reviewed_at")
    confirmed_at = _parse_dt(proof.get("confirmed_at"), "proof_confirmed_at")
    if confirmed_at < reviewed_at:
        _fail("proof_time_order", "confirmed_at must be >= reviewed_at")
    if now is not None:
        now_dt = _parse_dt(now, "now")
        if confirmed_at > now_dt:
            _fail("proof_not_yet_confirmed", "confirmed_at is in the future relative to evaluation time")
    valid_until = None
    if proof.get("valid_until") is not None:
        valid_until = _parse_dt(proof.get("valid_until"), "proof_valid_until")
        if valid_until <= confirmed_at:
            _fail("invalid_proof_validity", "valid_until must be after confirmed_at")
    invalidated_at = None
    if proof.get("invalidated_at") is not None:
        invalidated_at = _parse_dt(proof.get("invalidated_at"), "proof_invalidated_at")
    if expected_scope:
        if expected_scope.get("campaign_ref") is not None and expected_scope.get("campaign_ref") != scope.get("campaign_ref"):
            _fail("completeness_proof_scope_mismatch", "campaign_ref mismatch")
        if expected_scope.get("target_refs") is not None and set(expected_scope.get("target_refs") or []) != set(targets):
            _fail("completeness_proof_scope_mismatch", "target_refs mismatch")
        if expected_scope.get("as_of") is not None and str(expected_scope.get("as_of"))[:10] != str(scope.get("as_of"))[:10]:
            _fail("completeness_proof_scope_mismatch", "as_of mismatch")
    if status == "complete":
        if proof.get("superseded_by_ref"):
            _fail("proof_status_conflict", "complete proof cannot carry superseded_by_ref")
        if proof.get("contradiction_refs"):
            _fail("proof_status_conflict", "complete proof cannot carry contradiction_refs")
        if proof.get("missing_targets"):
            _fail("proof_status_conflict", "complete proof cannot carry missing_targets")
    elif status == "partial":
        mt = proof.get("missing_targets")
        if not isinstance(mt, list) or not mt:
            _fail("missing_proof_missing_targets", "partial proof requires non-empty missing_targets")
    elif status == "unknown":
        if not _nonempty_str(proof.get("reason")):
            _fail("missing_proof_reason", "unknown proof requires reason")
    elif status == "contradictory":
        cr = proof.get("contradiction_refs")
        if not isinstance(cr, list) or not cr:
            _fail("missing_proof_contradictions", "contradictory proof requires contradiction_refs")
    elif status == "superseded":
        if not _nonempty_str(proof.get("superseded_by_ref")):
            _fail("missing_proof_superseded_by", "superseded proof requires superseded_by_ref")
    elif status == "expired":
        if proof.get("valid_until") is None and proof.get("invalidated_at") is None:
            _fail("missing_proof_expiry", "expired proof requires valid_until or invalidated_at")
    elif status == "not_applicable":
        if not _nonempty_str(proof.get("reason")):
            _fail("missing_proof_reason", "not_applicable proof requires reason")
    proof = dict(proof)
    proof["_parsed_confirmed_at"] = confirmed_at
    if valid_until is not None:
        proof["_parsed_valid_until"] = valid_until
    if invalidated_at is not None:
        proof["_parsed_invalidated_at"] = invalidated_at
    return proof


def completeness_proof_digest(proof: dict) -> str:
    clean = {k: v for k, v in proof.items() if not str(k).startswith("_parsed_")}
    return hashlib.sha256(_canonical_json(clean).encode("utf-8")).hexdigest()


def completeness_proof_allows_exact(proof: dict, *, now: Any, expected_scope: dict | None = None) -> bool:
    try:
        checked = validate_completeness_proof(proof, now=now, expected_scope=expected_scope)
    except GuardError:
        return False
    if checked.get("proof_status") != "complete":
        return False
    now_dt = _parse_dt(now, "now")
    if checked["_parsed_confirmed_at"] > now_dt:
        return False
    if checked.get("invalidated_at") is not None and checked["_parsed_invalidated_at"] <= now_dt:
        return False
    if checked.get("valid_until") is not None and now_dt >= checked["_parsed_valid_until"]:
        return False
    if checked.get("superseded_by_ref") or checked.get("contradiction_refs"):
        return False
    return True


def validate_seat_aggregate_result(result: dict, proofs: dict | None = None, *, now: Any = None) -> dict:
    if not isinstance(result, dict):
        _fail("invalid_aggregate_result", "result must be object")
    query_kind = result.get("query_kind")
    if not query_kind:
        _fail("missing_query_kind", "stored aggregate must carry query_kind")
    if query_kind not in ALLOWED_QUERY_KINDS:
        _fail("unsupported_query_kind", repr(query_kind))
    rule_version = result.get("rule_version")
    if rule_version not in ALLOWED_RULE_VERSIONS:
        _fail("invalid_rule_version", repr(rule_version))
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
        if rule_version == "seat-aggregation-v3":
            targets = result.get("query_targets") or result.get("targets") or []
            proof_ref = result.get("completeness_proof_ref")
            if not _nonempty_str(proof_ref):
                _fail("exact_without_completeness_proof", "v3 exact requires completeness_proof_ref")
            proof = result.get("completeness_proof")
            if proof is None and proofs:
                proof = proofs.get(proof_ref)
            if not isinstance(proof, dict):
                _fail("completeness_proof_missing", "referenced proof object unavailable")
            if proof.get("id") != proof_ref:
                _fail("completeness_proof_ref_mismatch", "result proof_ref != proof.id")
            digest = completeness_proof_digest(proof)
            if result.get("completeness_proof_digest") != digest:
                _fail("completeness_proof_digest_mismatch", "completeness_proof_digest mismatch")
            if not _is_sha256(result.get("corpus_checksum")):
                _fail("missing_corpus_checksum", "v3 exact requires corpus_checksum")
            if result.get("corpus_checksum") != proof.get("corpus_checksum"):
                _fail("completeness_proof_checksum_mismatch", "result corpus_checksum != proof corpus_checksum")
            expected_scope = {"campaign_ref": campaign, "target_refs": targets, "as_of": as_of}
            eval_now = _proof_eval_time(result, now)
            checked = validate_completeness_proof(proof, now=eval_now, expected_scope=expected_scope)
            if checked.get("proof_status") != "complete":
                _fail("exact_without_complete_proof", f"proof_status={checked.get('proof_status')}")
            if checked.get("invalidated_at") is not None and checked["_parsed_invalidated_at"] <= eval_now:
                _fail("completeness_proof_expired", "proof invalidated before evaluation")
            if checked.get("valid_until") is not None and eval_now >= checked["_parsed_valid_until"]:
                _fail("completeness_proof_expired", "proof valid_until expired")
            if checked["_parsed_confirmed_at"] > eval_now:
                _fail("completeness_proof_not_yet_confirmed", "proof confirmed after evaluation")
            if checked.get("superseded_by_ref"):
                _fail("completeness_proof_superseded", "proof superseded")
            if checked.get("contradiction_refs"):
                _fail("completeness_proof_contradictory", "proof contradictory")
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
    _parse_dt(change.get("effective_at"), "effective_at")
    if len(set(sources)) != len(sources):
        _fail("duplicate_source", "source_refs contain duplicates")
    if len(set(targets)) != len(targets):
        _fail("duplicate_target", "target_refs contain duplicates")
    if set(sources) & set(targets):
        _fail("self_or_overlapping_change", "source and target must be disjoint")
    if existing_ids is not None:
        known = set(existing_ids)
        for r in sources:
            if r not in known:
                _fail("unknown_identity_ref", str(r))
        for r in targets:
            if kind == "split":
                if r in known:
                    _fail("split_target_exists", str(r))
            elif r not in known:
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
        for s in sources:
            if lineage.get(s) != targets[0]:
                _fail("unmerge_without_merge", "no applied merge to unmerge for source")
    elif kind == "split":
        if len(sources) != 1 or len(targets) < 2:
            _fail("invalid_split_cardinality", "split requires one source and >=2 targets")
        if lineage.get(sources[0]) is not None:
            _fail("split_merged_source", "merged source requires unmerge before split")
    return change


class IdentityMutationCoordinator:
    """Serialized identity mutation coordinator (models canonical lock order).

    SQL prototype serializes critical identity mutations under an advisory
    xact lock / SERIALIZABLE retry, validating cycle/merge rules after the lock.
    """

    def __init__(self, existing_ids: Iterable[str] | None = None):
        self._lock = threading.RLock()
        self.existing_ids = set(existing_ids or [])
        self.lineage: dict[str, str] = {}
        self.history: list[dict] = []

    def apply(self, change: dict) -> dict:
        with self._lock:
            checked = validate_identity_change(change, self.existing_ids, self.lineage)
            if change.get("change_kind") == "merge":
                self.lineage = dict(checked.get("lineage_after") or self.lineage)
            elif change.get("change_kind") == "unmerge":
                srcs = change.get("source_refs") or []
                tgt = (change.get("target_refs") or [None])[0]
                for s in srcs:
                    if self.lineage.get(s) == tgt:
                        self.lineage.pop(s, None)
            if change.get("change_kind") == "split":
                self.existing_ids.update(change.get("target_refs") or [])
            self.history.append(copy.deepcopy(change))
            return checked


def _period_bounds(record: dict) -> dict:
    if isinstance(record.get("valid_period"), dict):
        vp = record["valid_period"]
        if vp.get("unknown") is True:
            return {"from": None, "to": None, "open_from": False, "open_to": False, "unknown": True}
        return {
            "from": vp.get("start", vp.get("valid_from")),
            "to": vp.get("end", vp.get("valid_to")),
            "open_from": bool(vp.get("open_start", vp.get("valid_from_open", False))),
            "open_to": bool(vp.get("open_end", vp.get("valid_to_open", False))),
            "unknown": bool(vp.get("unknown", False)),
        }
    return {
        "from": record.get("valid_from"),
        "to": record.get("valid_to"),
        "open_from": bool(record.get("open_start", record.get("valid_from_open", False))),
        "open_to": bool(record.get("open_end", record.get("valid_to_open", False))),
        "unknown": bool(record.get("unknown", False) or record.get("period_status") in {"unknown", "not_stated"}),
    }


def _covers_record(record: dict, as_of: date) -> bool | None:
    p = _period_bounds(record)
    if p["unknown"]:
        return None
    try:
        vf = _parse_date(p["from"], "valid_from") if p["from"] not in (None, "") else None
        vt = _parse_date(p["to"], "valid_to") if p["to"] not in (None, "") else None
    except GuardError:
        return None
    if p["from"] in (None, "") and not p["open_from"]:
        start_ok: bool | None = None
    elif p["from"] in (None, ""):
        start_ok = True
    else:
        start_ok = as_of >= vf
    if p["to"] in (None, "") and not p["open_to"]:
        end_ok: bool | None = None
    elif p["to"] in (None, ""):
        end_ok = True
    else:
        end_ok = as_of < vt  # half-open [from, to)
    if start_ok is False or end_ok is False:
        return False
    if start_ok is True and end_ok is True:
        return True
    return None


def _effective_status(record: dict, at: datetime | None, all_records: list[dict],
                      valid_day: date | None = None) -> str:
    history = record.get("status_history")
    base = record.get("status", "accepted")
    status = base
    if isinstance(history, list) and history:
        entries = []
        for entry in history:
            if not isinstance(entry, dict):
                continue
            ts_raw = entry.get("at") or entry.get("changed_at") or entry.get("recorded_at")
            if ts_raw is None:
                continue
            try:
                ts = _parse_dt(ts_raw, "status_history")
            except GuardError:
                continue
            entries.append((ts, entry.get("status", base)))
        entries.sort(key=lambda x: x[0])
        if at is None:
            status = entries[-1][1] if entries else base
        else:
            eff = None
            for ts, st in entries:
                if ts <= at:
                    eff = st
                else:
                    break
            status = eff if eff is not None else "unknown"
    if base == "retracted" and record.get("retracted_at") is not None and at is not None:
        r_at = _parse_dt(record["retracted_at"], "retracted_at")
        if at < r_at:
            status = "accepted"
    if status in {"accepted", "active"} and at is not None:
        rid = record.get("id")
        for other in all_records:
            if other is record:
                continue
            try:
                ots = _parse_dt(other.get("recorded_at"), "recorded_at")
            except (GuardError, TypeError):
                continue
            if ots > at:
                continue
            sup = other.get("supersedes")
            if sup == rid or (isinstance(sup, list) and rid in sup):
                ost = other.get("status", "accepted")
                if ost in {"accepted", "active"} and (other.get("retracted_at") is None or _parse_dt(other["retracted_at"], "retracted_at") > at):
                    # A future correction recorded now but valid later does not
                    # supersede the old value before its valid_from.
                    if valid_day is None or _covers_record(other, valid_day) is True:
                        return "superseded"
    return status


def boundary_state(value: Any, explicit_open: bool = False) -> str:
    if value in (None, ""):
        return "open" if explicit_open else "unknown"
    if isinstance(value, str) and value.strip().lower() in {"unknown", "not_stated", "?"}:
        if explicit_open:
            _fail("open_with_unknown", "explicit open flag cannot carry unknown marker")
        return "unknown"
    if explicit_open:
        _fail("open_with_value", "explicit open flag cannot carry a value")
    return "known"


def validate_interval(valid_from: Any, valid_to: Any,
                      from_open: bool = False, to_open: bool = False,
                      unknown: bool = False) -> dict:
    if unknown:
        return {"valid": True, "from": "unknown", "to": "unknown", "open_from": False,
                "open_to": False, "empty": False, "state": "unknown"}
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
    state = "complete" if state_from == "known" and state_to == "known" else (
        "partial" if "unknown" in {state_from, state_to} else "open")
    return {"valid": True, "from": state_from, "to": state_to,
            "open_from": state_from == "open", "open_to": state_to == "open",
            "empty": empty, "state": state}


def validate_event_ordering(observed_at: Any = None, recorded_at: Any = None,
                            decided_at: Any = None, published_at: Any = None) -> dict:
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


def _period_contains(v: dict, valid_at: date) -> bool | None:
    """Half-open containment with explicit unknown semantics.

    Returns True only for definite containment; False for definite exclusion
    (including empty interval); None when valid period/boundary is unknown.
    NULL without explicit open flag is NEVER infinity.
    """
    return _covers_record(v, valid_at)


def _value_key(v: Any) -> str:
    return _canonical_json(v)


def bitemporal_value_at(versions: list[dict], valid_at: Any, known_at: Any) -> dict:
    """Combined bitemporal query aligned with Stage 02 temporal_identity."""
    try:
        vday = _parse_date(valid_at, "valid_at")
    except GuardError:
        return {"status": "unknown", "value": None, "reason": "invalid_valid_at"}
    try:
        known = _parse_dt(known_at, "known_at")
    except GuardError:
        return {"status": "unknown", "value": None, "reason": "invalid_known_at"}
    known_records = []
    knowledge_unknown = []
    for a in versions:
        if a.get("recorded_at") in (None, ""):
            if _effective_status(a, None, versions) not in {"retracted", "rejected", "draft", "withdrawn", "superseded"}:
                knowledge_unknown.append(str(a.get("id")))
            continue
        try:
            rec = _parse_dt(a.get("recorded_at"), "recorded_at")
        except GuardError:
            knowledge_unknown.append(str(a.get("id")))
            continue
        if rec <= known:
            known_records.append(a)
    applicable = []
    period_unknown = []
    for a in known_records:
        eff = _effective_status(a, known, known_records, vday)
        if eff not in {"accepted", "active"}:
            continue
        if a.get("retracted_at") is not None:
            try:
                if _parse_dt(a["retracted_at"], "retracted_at") <= known:
                    continue
            except GuardError:
                continue
        cov = _covers_record(a, vday)
        if cov is True:
            applicable.append(a)
        elif cov is None:
            period_unknown.append(a)
    if not applicable:
        if period_unknown:
            return {"status": "unknown", "value": None,
                    "candidates": [x.get("value") for x in period_unknown],
                    "reason": "valid_period_unknown",
                    "knowledge_unknown_ids": sorted(knowledge_unknown)}
        return {"status": "unknown", "value": None, "candidates": [],
                "reason": "no_known_valid_assertion",
                "knowledge_unknown_ids": sorted(knowledge_unknown)}
    distinct = {_value_key(a.get("value")) for a in applicable}
    if len(distinct) > 1:
        return {"status": "contradictory", "value": None,
                "candidates": [a.get("value") for a in applicable],
                "assertions": sorted(str(a.get("id")) for a in applicable),
                "knowledge_unknown_ids": sorted(knowledge_unknown)}
    winner = sorted(applicable, key=lambda a: (
        _parse_dt(a.get("recorded_at"), "recorded_at"),
        str(a.get("version", ""))), reverse=False)[-1]
    return {"status": "known", "value": winner.get("value"),
            "assertions": sorted(str(a.get("id")) for a in applicable),
            "knowledge_unknown_ids": sorted(knowledge_unknown)}


def value_at(assertions: list[dict], as_of: Any, known_at: Any = None) -> dict:
    if known_at is not None:
        return bitemporal_value_at(assertions, as_of, known_at)
    try:
        d = _parse_date(as_of, "as_of")
    except GuardError:
        return {"status": "unknown", "value": None, "reason": "invalid_valid_at"}
    applicable = []
    unknown_period = []
    for a in assertions:
        st = _effective_status(a, None, assertions, d)
        if st in {"retracted", "rejected", "draft", "withdrawn", "superseded"}:
            continue
        if a.get("retracted_at") is not None:
            continue
        cov = _covers_record(a, d)
        if cov is True:
            applicable.append(a)
        elif cov is None:
            unknown_period.append(a)
    if not applicable:
        if unknown_period:
            return {"status": "unknown", "value": None,
                    "candidates": [x.get("value") for x in unknown_period],
                    "reason": "valid_period_unknown"}
        return {"status": "unknown", "value": None, "candidates": [],
                "reason": "no_valid_assertion"}
    if len({_value_key(a.get("value")) for a in applicable}) > 1:
        return {"status": "contradictory", "value": None,
                "candidates": [a.get("value") for a in applicable],
                "assertions": sorted(str(a.get("id")) for a in applicable)}
    accepted = [a for a in applicable if a.get("status", "accepted") in {"accepted", "active"}]
    if not accepted:
        return {"status": "unverified", "value": applicable[0].get("value"),
                "candidates": [a.get("value") for a in applicable]}
    return {"status": "known", "value": accepted[0].get("value"),
            "assertions": sorted(str(a.get("id")) for a in accepted)}


def known_at(records: list[dict], as_of: Any, known_field: str = "recorded_at") -> list[dict]:
    try:
        ts = _parse_dt(as_of, "known_at")
    except GuardError:
        return []
    out = []
    for r in records:
        if known_field not in r or r.get(known_field) in (None, ""):
            continue
        try:
            rts = _parse_dt(r.get(known_field), known_field)
        except GuardError:
            continue
        if rts <= ts:
            out.append(r)
    return out


def published_at(publications: list[dict], as_of: Any) -> list[dict]:
    try:
        ts = _parse_dt(as_of, "published_at")
    except GuardError:
        return []
    out = []
    for p in publications:
        if p.get("published_at") in (None, ""):
            continue
        try:
            pub_ts = _parse_dt(p.get("published_at"), "published_at")
        except GuardError:
            continue
        if pub_ts > ts:
            continue
        if p.get("retracted_at") not in (None, ""):
            try:
                ret_ts = _parse_dt(p.get("retracted_at"), "retracted_at")
            except GuardError:
                continue
            if ret_ts <= ts:
                continue
        if p.get("status") == "retracted" and p.get("retracted_at") in (None, ""):
            continue
        out.append(p)
    return out


def history(records: list[dict], sort_field: str = "recorded_at") -> list[dict]:
    return sorted(records, key=lambda r: (str(r.get(sort_field) or ""), str(r.get("id", ""))))


def retro_correct(records: list[dict], correction: dict) -> list[dict]:
    new = copy.deepcopy(correction)
    if new.get("recorded_at") in (None, ""):
        _fail("correction_requires_recorded_at", "retro correction requires recorded_at")
    _parse_dt(new.get("recorded_at"), "recorded_at")
    versions = [r.get("version") for r in records if isinstance(r.get("version"), int)]
    new.setdefault("version", (max(versions) + 1) if versions else 1)
    if "supersedes" not in new and records:
        candidates = records
        subject = new.get("subject_ref")
        predicate = new.get("predicate")
        if subject is not None or predicate is not None:
            same = [r for r in records if r.get("subject_ref") == subject and r.get("predicate") == predicate]
            if same:
                candidates = same
        ordered = history(candidates)
        new["supersedes"] = ordered[-1].get("id")
    return [copy.deepcopy(r) for r in records] + [new]


# --- Fact acceptance & receipts ------------------------------------------
def validate_fact_acceptance(command: dict, *, canonical_reader: Callable | None = None) -> dict:
    """Validate an acceptance command. accepted_value here is an operation input.

    The persistent receipt is validated separately by
    validate_accepted_fact_receipt and never stores independent accepted_value.
    """
    if not isinstance(command, dict):
        _fail("invalid_fact", "fact acceptance command must be object")
    if not command.get("subject_ref") or not command.get("predicate"):
        _fail("missing_fact_subject", "subject_ref/predicate required")
    claim_refs = command.get("claim_refs")
    if not isinstance(claim_refs, list) or len(claim_refs) == 0:
        _fail("missing_claims", "accepted fact requires >=1 claim_refs")
    if "accepted_value" not in command or command.get("accepted_value") is None:
        _fail("missing_accepted_value", "accepted_value input required for acceptance command")
    if not command.get("decision_ref"):
        _fail("missing_decision", "accepted fact requires decision_ref")
    if not command.get("canonical_target_ref") or not command.get("canonical_version_ref"):
        _fail("missing_canonical_refs", "canonical_target_ref and canonical_version_ref required")
    for fld in ("scope_refs",):
        v = command.get(fld)
        if not isinstance(v, list) or not v:
            _fail("missing_scope", "scope_refs non-empty list required")
    if not command.get("valid_period") and not (command.get("valid_from") or command.get("valid_from_open") or command.get("unknown_period")):
        _fail("missing_valid_period", "valid period required")
    if command.get("valid_period"):
        vp = command["valid_period"]
        if isinstance(vp, dict) and not vp.get("unknown"):
            validate_interval(vp.get("start", vp.get("valid_from")),
                              vp.get("end", vp.get("valid_to")),
                              bool(vp.get("open_start", vp.get("valid_from_open", False))),
                              bool(vp.get("open_end", vp.get("valid_to_open", False))))
    for fld in ("schema_version", "canonicalization_version", "value_type"):
        if not _nonempty_str(command.get(fld)):
            _fail(f"missing_{fld}", f"{fld} required")
    digest = command.get("value_digest")
    if not _is_sha256(digest):
        _fail("invalid_value_digest", "value_digest must be lowercase sha256 hex")
    expected = canonical_value_digest(command.get("accepted_value"))
    if digest != expected:
        _fail("value_digest_mismatch", "value_digest does not match canonical serialization of accepted_value input")
    if canonical_reader is not None:
        canonical_value = canonical_reader(command["canonical_target_ref"], command["canonical_version_ref"])
        if canonical_value is None:
            _fail("canonical_version_missing", "canonical version not found")
        if canonical_value_digest(canonical_value) != digest:
            _fail("canonical_value_mismatch", "command accepted_value differs from canonical version")
    return command


def validate_accepted_fact_receipt(receipt: dict, *,
                                   canonical_reader: Callable | None = None,
                                   canonical_version_digest: str | None = None) -> dict:
    if not isinstance(receipt, dict):
        _fail("invalid_fact_receipt", "receipt must be object")
    if "accepted_value" in receipt:
        _fail("stored_independent_value_forbidden", "receipt must not store accepted_value; use canonical version read")
    for fld in ("subject_ref", "predicate", "decision_ref", "canonical_target_ref",
                "canonical_version_ref", "value_type", "schema_version", "canonicalization_version"):
        if not _nonempty_str(receipt.get(fld)):
            _fail(f"missing_receipt_{fld}", f"required {fld}")
    if not isinstance(receipt.get("claim_refs"), list) or not receipt.get("claim_refs"):
        _fail("missing_claims", "receipt requires claim_refs >=1")
    if not isinstance(receipt.get("scope_refs"), list) or not receipt.get("scope_refs"):
        _fail("missing_scope", "receipt requires scope_refs >=1")
    if not receipt.get("valid_period") and not receipt.get("valid_from_open") and not receipt.get("valid_until_open"):
        _fail("missing_valid_period", "receipt requires valid_period/unknown marker")
    if not _is_sha256(receipt.get("value_digest")):
        _fail("invalid_value_digest", "value_digest must be lowercase sha256 hex")
    if canonical_reader is not None:
        val = canonical_reader(receipt["canonical_target_ref"], receipt["canonical_version_ref"])
        if val is None:
            _fail("canonical_version_missing", "canonical version not found")
        if canonical_value_digest(val) != receipt["value_digest"]:
            _fail("canonical_value_mismatch", "receipt digest does not match canonical version")
    if canonical_version_digest is not None and canonical_version_digest != receipt["value_digest"]:
        _fail("canonical_value_mismatch", "receipt digest does not match supplied canonical version digest")
    return receipt


# --- Idempotency and outbox ----------------------------------------------
def execute_local_idempotent(store: dict, scope: str, key: str, payload_digest: str,
                             effect_fn: Callable[[], Any],
                             lock: threading.RLock | None = None) -> tuple[str, Any]:
    """Atomic local command model: effect + result + idempotency row commit together.

    Same key/same answer replays stored result; same key/different digest raises
    conflict without side effects; effect exception leaves no reservation.
    """
    k = (scope, key)
    def _run():
        existing = store.get(k)
        if existing is not None:
            if existing.get("payload_digest") != payload_digest:
                _fail("idempotency_conflict", "same key with different payload digest")
            if existing.get("status") != "completed":
                _fail("idempotency_in_progress", "recorded without committed effect")
            return ("replay", existing.get("result"))
        result = effect_fn()
        if result is None:
            _fail("idempotency_effect_missing", "effect returned no result")
        store[k] = {"payload_digest": payload_digest, "status": "completed", "result": result}
        return ("new", result)
    if lock is None:
        return _run()
    with lock:
        return _run()


def idempotency_decide(store: dict, scope: str, key: str, payload_digest: str) -> tuple[str, Any]:
    k = (scope, key)
    if k not in store:
        store[k] = {"digest": payload_digest, "value": None, "status": "in_progress"}
        return ("new", None)
    if store[k].get("digest") != payload_digest:
        _fail("idempotency_conflict", "same key with different payload digest")
    if store[k].get("status") == "in_progress":
        _fail("idempotency_in_progress", "previous attempt has not committed an effect")
    return ("replay", store[k].get("value"))


def idempotency_complete(store: dict, scope: str, key: str, value: Any) -> None:
    k = (scope, key)
    if k not in store:
        _fail("idempotency_unknown", "record not started")
    if store[k].get("status") != "in_progress":
        _fail("idempotency_state_conflict", "record is not in progress")
    store[k]["value"] = value
    store[k]["status"] = "completed"


def long_idempotency_transition(current_state: str, event: str) -> str:
    if current_state not in LONG_IDEMPOTENCY_STATES:
        _fail("invalid_idempotency_state", repr(current_state))
    nxt = LONG_IDEMPOTENCY_TRANSITIONS.get((current_state, event))
    if nxt is None:
        _fail("invalid_idempotency_transition", f"{current_state} + {event}")
    return nxt


def apply_outbox_event(outbox: dict, processed: dict, effects: dict, event_id: str,
                       effect_fn: Callable[[dict], Any]) -> str:
    """Process outbox event atomically: effect + processed marker in one transaction.

    A processed marker without an effect is a corruption and is rejected.
    """
    if event_id in processed:
        if event_id not in effects:
            _fail("outbox_effect_missing", "processed event has no recorded effect")
        return "duplicate"
    if event_id not in outbox:
        _fail("outbox_event_missing", repr(event_id))
    effect = effect_fn(outbox[event_id])
    if effect is None:
        _fail("outbox_effect_missing", "effect handler produced no effect")
    effects[event_id] = effect
    processed[event_id] = {"status": "processed", "effect_ref": event_id}
    return "applied"


def validate_outbox_state(processed: dict, effects: dict) -> bool:
    missing = sorted(set(processed) - set(effects))
    if missing:
        _fail("outbox_effect_missing", f"processed events without effects: {missing}")
    return True


# --- Access / revocation guards ------------------------------------------
def normalize_scope_value(raw: Any) -> tuple[str, Any]:
    if raw is None:
        return ("omitted", None)
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return ("omitted", None)
        low = s.lower()
        if low in {"unknown", "not_stated", "unverified", "?"}:
            return ("unknown", None)
        if low in {"*", "unrestricted", "all"}:
            return ("unrestricted", None)
        if low in {"not_applicable", "n/a", "na"}:
            return ("not_applicable", None)
        return ("explicit", s)
    if isinstance(raw, dict):
        kind = raw.get("kind")
        if kind in SCOPE_KINDS:
            if kind == "explicit":
                val = raw.get("value")
                if val in (None, "") or (isinstance(val, str) and val.strip().lower() in {"unknown", "not_stated", "?"}):
                    return ("unknown", None)
                return ("explicit", val)
            if kind in {"unrestricted", "not_applicable", "unknown", "omitted"}:
                return (kind, None)
        if raw.get("unknown") is True:
            return ("unknown", None)
        if raw.get("unrestricted") is True:
            return ("unrestricted", None)
        if raw.get("not_applicable") is True:
            return ("not_applicable", None)
        if "value" in raw:
            return normalize_scope_value(raw.get("value"))
        return ("unknown", None)
    return ("unknown", None)


def _scope_match(grant_raw: Any, request_raw: Any) -> bool:
    gk, gv = normalize_scope_value(grant_raw)
    rk, rv = normalize_scope_value(request_raw)
    if rk in {"omitted", "unknown"}:
        return False  # fail closed on missing/unknown request context
    if gk in {"omitted", "unknown"}:
        return False  # fail closed on missing/unknown grant scope
    if rk == "not_applicable":
        return gk == "not_applicable"
    if rk == "explicit":
        if gk == "explicit":
            return gv == rv
        return gk == "unrestricted"
    if rk == "unrestricted":
        return gk == "unrestricted"
    return False


def _grant_scope(grant: dict, dim: str) -> Any:
    scope = grant.get("scope") if isinstance(grant.get("scope"), dict) else {}
    aliases = {
        "organization": ("organization", "organization_scope", "organization_id"),
        "module": ("module", "module_scope", "module_id"),
        "object": ("object", "object_scope", "object_ref"),
        "release": ("release", "release_scope", "release_id"),
        "status": ("data_status", "data_status_scope", "status_scope"),
    }[dim]
    for a in aliases:
        if a in scope:
            return scope[a]
        if a in grant and not (dim == "status" and a == "status"):
            return grant[a]
    # top-level status is grant lifecycle status, not data_status scope; do not
    # treat it as data status scope.
    if dim == "status" and isinstance(grant.get("scope"), dict) and "status" in grant["scope"]:
        return grant["scope"]["status"]
    return None


def _server_identity(request: dict) -> dict | None:
    ident = request.get("server_identity")
    if not isinstance(ident, dict):
        return None
    if ident.get("source") != "server_session":
        return None
    if not _nonempty_str(ident.get("actor_ref")):
        return None
    roles = ident.get("roles")
    if not isinstance(roles, list) or not all(isinstance(r, str) and r.strip() for r in roles):
        return None
    if not _nonempty_str(ident.get("authorization_version")):
        return None
    return ident


def _grant_period_contains(grant: dict, now_dt: datetime) -> bool:
    period = grant.get("valid_period")
    if period is None:
        period = {
            "valid_from": grant.get("valid_from"),
            "valid_to": grant.get("valid_to"),
            "valid_from_open": grant.get("valid_from_open", False),
            "valid_to_open": grant.get("valid_to_open", False),
            "unknown": grant.get("unknown_period", False),
        }
    if not isinstance(period, dict):
        return False
    if period.get("unknown") is True:
        return False
    p = _period_bounds({"valid_period": period})
    if p["unknown"]:
        return False
    # implicit NULL without open flag is unknown -> deny (fail closed)
    if p["from"] in (None, "") and not p["open_from"]:
        return False
    if p["to"] in (None, "") and not p["open_to"]:
        return False
    cov = _covers_record({"valid_period": period}, now_dt.date())
    # do not collapse datetime_to boundary to date; check full timestamp where provided
    if cov is False:
        return False
    if cov is None:
        return False
    if p["from"] not in (None, ""):
        vf = _parse_date(p["from"], "valid_from")
        if now_dt.date() < vf:
            return False
    if p["to"] not in (None, ""):
        try:
            vt_date = _parse_date(p["to"], "valid_to")
            if now_dt.date() >= vt_date:
                # if to has timestamp > midnight, compare full datetime below
                if len(str(p["to"])) > 10:
                    vt_dt = _parse_dt(p["to"], "valid_to")
                    if now_dt >= vt_dt:
                        return False
                else:
                    return False
        except GuardError:
            return False
    return True


def access_allowed(grant: dict, request: dict, *, now: Any = None) -> bool:
    if not isinstance(grant, dict) or not isinstance(request, dict):
        return False
    try:
        if grant.get("status") != "active":
            return False
        operation = request.get("operation")
        if not _nonempty_str(operation):
            return False
        permission = grant.get("permission")
        if not _nonempty_str(permission) or permission != operation:
            return False
        req_now = now if now is not None else (request.get("now") if request.get("now") is not None else request.get("at"))
        if req_now is None:
            return False  # fail closed: no authoritative as_of
        try:
            now_dt = _parse_dt(req_now, "now")
        except GuardError:
            return False
        if not _grant_period_contains(grant, now_dt):
            return False
        ident = _server_identity(request)
        if ident is None:
            return False
        if grant.get("actor_ref"):
            if grant.get("actor_ref") != ident["actor_ref"]:
                return False
        elif grant.get("role_ref"):
            if grant.get("role_ref") not in ident["roles"]:
                return False
        else:
            return False
        if not _nonempty_str(grant.get("authorization_version")):
            return False
        if grant.get("authorization_version") != ident.get("authorization_version"):
            return False
        req_scope = request.get("scope")
        if not isinstance(req_scope, dict):
            return False
        for dim in SCOPE_DIMENSIONS:
            if dim not in req_scope:
                return False  # omitted request dimension fails closed
            if not _scope_match(_grant_scope(grant, dim), req_scope.get(dim)):
                return False
        return True
    except GuardError:
        return False


def filter_visible_rows(grant: dict, rows: Iterable[dict], *, now: Any = None,
                        identity: dict | None = None, operation: str = "read") -> list[dict]:
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("revoked") is True:
            continue
        status_raw = row.get("status")
        rk, rv = normalize_scope_value(status_raw)
        if rk != "explicit" or str(rv).lower() in DENIED_ROW_STATUSES:
            continue
        org = row.get("organization") if row.get("organization") is not None else (row.get("organization_id") if row.get("organization_id") is not None else row.get("organization_scope"))
        module = row.get("module") if row.get("module") is not None else row.get("module_id")
        obj = row.get("object") if row.get("object") is not None else (row.get("object_ref") if row.get("object_ref") is not None else row.get("id"))
        rel = row.get("release") if row.get("release") is not None else (row.get("release_ref") if row.get("release_ref") is not None else row.get("release_id"))
        req = {
            "operation": operation,
            "scope": {
                "organization": org,
                "module": module,
                "object": obj,
                "release": rel,
                "status": status_raw,
            },
            "server_identity": identity,
            "now": now,
        }
        # client-supplied identity / time fields are ignored; only authoritative values above count
        if access_allowed(grant, req, now=now):
            out.append(row)
    return out


class EpochCoordinator:
    """Models share (emit gate) / exclusive (revoke) epoch lock protocol.

    Compute may run under a repeatable-read snapshot, capturing an epoch lease.
    Revocation takes the exclusive lock, bumps epoch, marks grant revoked and
    only then commits. Every chunk/export goes through emit_gate in a fresh
    read-committed transaction acquiring the shared lock; stale epoch or revoked
    grant denies emission. Residual window after the final gate commit/send is
    documented in concurrency-contract.md/access-control.md.
    """

    def __init__(self, epoch: int = 1):
        self._cond = threading.Condition()
        self.epoch = epoch
        self.revoked: set[str] = set()
        self._active_emits = 0
        self._exclusive = False

    def begin_compute(self, grant_id: str | None = None) -> dict:
        with self._cond:
            return {"epoch": self.epoch, "grant_id": grant_id}

    def revoke(self, grant_id: str | None = None) -> int:
        with self._cond:
            while self._exclusive or self._active_emits > 0:
                self._cond.wait()
            self._exclusive = True
            self.epoch += 1
            if grant_id:
                self.revoked.add(grant_id)
            self._exclusive = False
            self._cond.notify_all()
            return self.epoch

    def is_revoked(self, grant_id: str | None) -> bool:
        with self._cond:
            return bool(grant_id and grant_id in self.revoked)

    def emit_gate(self, lease: dict, grant: dict, request: dict, *, now: Any,
                  grant_id: str | None = None, emit_fn: Callable[[], Any] | None = None) -> Any:
        if not isinstance(lease, dict) or "epoch" not in lease:
            _fail("emit_denied_missing_lease", "compute lease required")
        gid = grant_id if grant_id is not None else lease.get("grant_id")
        if gid is None and isinstance(grant, dict):
            gid = grant.get("id")
        with self._cond:
            while self._exclusive:
                self._cond.wait()
            self._active_emits += 1
        try:
            if self.is_revoked(gid):
                _fail("emit_denied_revoked", "grant revoked before emit gate")
            if lease.get("epoch") != self.epoch:
                _fail("emit_denied_stale_epoch", "authorization epoch changed after compute snapshot")
            if not access_allowed(grant, request, now=now):
                _fail("emit_denied_access", "fresh access check denied at emit gate")
            if emit_fn is not None:
                return emit_fn()
            return True
        finally:
            with self._cond:
                self._active_emits -= 1
                self._cond.notify_all()


# --- Editorial / extension guards ----------------------------------------
def validate_editorial_base(base_version: Any, current_version: Any) -> bool:
    if base_version is None or current_version is None:
        _fail("missing_base_version", "base and current versions required")
    if str(base_version) != str(current_version):
        _fail("stale_base_version", f"base {base_version} != current {current_version}")
    return True


_DEFAULT_KNOWN_COMPONENTS: set[str] | None = None


def _known_components() -> set[str]:
    global _DEFAULT_KNOWN_COMPONENTS
    if _DEFAULT_KNOWN_COMPONENTS is None:
        model_path = Path(__file__).resolve().parent.parent / "logical-model.json"
        if model_path.exists():
            try:
                model = json.loads(model_path.read_text(encoding="utf-8"))
                _DEFAULT_KNOWN_COMPONENTS = {c["logical_id"] for c in model.get("components", [])}
            except Exception:
                _DEFAULT_KNOWN_COMPONENTS = set()
        else:
            _DEFAULT_KNOWN_COMPONENTS = set()
    return _DEFAULT_KNOWN_COMPONENTS


def extension_definition_digest(defn: dict) -> str:
    fields = ("id", "extension_key", "extension_kind", "definition", "conceptual_type",
              "applies_to", "owner_scope", "cardinality", "unit", "unit_policy",
              "version", "status", "approved_by_decision_ref", "core_conflict")
    payload = {k: defn.get(k) for k in fields if k in defn}
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def validate_extension_definition(defn: dict, *, existing_definitions: Iterable[dict] | None = None,
                                  allowed_components: Iterable[str] | None = None,
                                  check_digest: bool = True) -> dict:
    if not isinstance(defn, dict):
        _fail("invalid_extension_definition", "definition must be object")
    for f in ("extension_key", "extension_kind", "definition", "applies_to", "version", "status",
              "owner_scope", "cardinality"):
        if not _nonempty_str(defn.get(f)):
            _fail(f"missing_extension_{f}", f"required {f}")
    if defn["extension_kind"] not in ALLOWED_EXTENSION_KINDS:
        _fail("unsupported_extension_kind", repr(defn["extension_kind"]))
    if defn.get("status") not in {"proposed", "approved", "rejected", "archived"}:
        _fail("invalid_extension_status", repr(defn.get("status")))
    if defn["cardinality"] not in ALLOWED_EXTENSION_CARDINALITIES:
        _fail("invalid_extension_cardinality", repr(defn["cardinality"]))
    if defn.get("core_conflict") is not False:
        _fail("core_conflict", "extension cannot override/duplicate core field or relation")
    if defn["extension_key"] in CORE_RESERVED_NAMES:
        _fail("core_conflict", f"reserved core name {defn['extension_key']}")
    owner_scope = defn["owner_scope"]
    if not (owner_scope == "global" or (isinstance(owner_scope, str) and owner_scope.startswith("organization:") and len(owner_scope.split(":", 1)[1].strip()) > 0)):
        _fail("invalid_owner_scope", "owner_scope must be global or organization:<ref>")
    applies = [x.strip() for x in re.split(r"[|,;]", defn["applies_to"]) if x.strip()]
    if not applies or any(not re.fullmatch(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*", x) for x in applies):
        _fail("invalid_applies_to", "applies_to must reference logical components")
    known = set(allowed_components) if allowed_components is not None else _known_components()
    if known and any(x not in known for x in applies):
        _fail("invalid_applies_to", f"unknown component in applies_to: {sorted(set(applies) - known)}")
    ctype = defn.get("conceptual_type")
    if defn["extension_kind"] == "property":
        if not _nonempty_str(ctype):
            _fail("missing_conceptual_type", "property extension requires conceptual_type")
        if ctype not in ALLOWED_EXTENSION_TYPES:
            _fail("unsupported_conceptual_type", repr(ctype))
    if ctype in {"quantity", "decimal", "money", "integer"}:
        if not _nonempty_str(defn.get("unit")):
            _fail("missing_extension_unit", f"{ctype} extension requires unit")
        if defn.get("unit_policy") not in {"fixed", "from_allowed_set"}:
            _fail("missing_extension_unit_policy", "unit_policy fixed/from_allowed_set required with unit")
    if defn.get("unit") is not None and defn.get("unit_policy") not in {"fixed", "from_allowed_set"}:
        _fail("missing_extension_unit_policy", "unit_policy required when unit set")
    if defn["status"] == "approved" and not _nonempty_str(defn.get("approved_by_decision_ref")):
        _fail("missing_decision", "approved extension requires approved_by_decision_ref")
    if defn.get("archived_from_status") is not None and defn["status"] != "archived":
        _fail("invalid_extension_status", "archived_from_status only for archived definition")
    if defn["status"] == "archived" and defn.get("superseded_by_ref") is None and not _nonempty_str(defn.get("archived_by_decision_ref")):
        _fail("missing_archive_decision", "archived extension requires archive decision or superseded_by_ref")
    digest_field = defn.get("canonical_payload_digest")
    digest = extension_definition_digest(defn)
    if check_digest:
        if not _is_sha256(digest_field):
            _fail("missing_canonical_payload_digest", "canonical_payload_digest required")
        if digest_field != digest:
            _fail("extension_digest_mismatch", "canonical_payload_digest mismatch")
    outcome = "new"
    if existing_definitions is not None:
        for ex in existing_definitions:
            if ex.get("extension_key") == defn["extension_key"] and str(ex.get("version")) == str(defn["version"]):
                ex_digest = ex.get("canonical_payload_digest") or extension_definition_digest(ex)
                if ex_digest == digest:
                    outcome = "replay"
                    break
                _fail("duplicate_extension_version", "same extension_key+version with different payload")
    result = dict(defn)
    result["_idempotency_outcome"] = outcome
    return result


def validate_typed_extension_value(value: dict, definition: dict, *,
                                   existing_values: Iterable[dict] | None = None,
                                   allowed_components: Iterable[str] | None = None) -> dict:
    if not isinstance(value, dict):
        _fail("invalid_extension_value", "value must be object")
    if not isinstance(definition, dict):
        _fail("invalid_definition", "definition must be object")
    if definition.get("status") == "archived":
        _fail("archived_definition", "archived definition cannot be used for new values")
    if definition.get("status") != "approved":
        _fail("unapproved_definition", "extension definition must be approved")
    ref = value.get("extension_definition_ref")
    def_id = definition.get("id") or definition.get("extension_key")
    if not _nonempty_str(ref) or ref not in {def_id, definition.get("extension_key"), f"{definition.get('extension_key')}@{definition.get('version')}"}:
        _fail("missing_extension_owner", "extension_definition_ref must match definition")
    owner_component = value.get("owner_component")
    owner_row = value.get("owner_row_ref")
    owner_ref = value.get("owner_ref")
    if not _nonempty_str(owner_component) and _nonempty_str(owner_ref) and ":" in owner_ref:
        owner_component = owner_ref.split(":", 1)[0]
    if not _nonempty_str(owner_component) or not _nonempty_str(owner_row if owner_row is not None else owner_ref):
        _fail("missing_extension_owner", "owner_component and owner_row_ref/owner_ref required")
    applies = [x.strip() for x in re.split(r"[|,;]", str(definition.get("applies_to", ""))) if x.strip()]
    if owner_component not in applies:
        _fail("owner_component_mismatch", f"{owner_component} not in definition.applies_to {applies}")
    known = set(allowed_components) if allowed_components is not None else _known_components()
    if known and owner_component not in known:
        _fail("owner_component_mismatch", f"unknown owner component {owner_component}")
    if not _nonempty_str(value.get("decision_ref")):
        _fail("missing_decision", "typed extension value requires decision_ref")
    if not value.get("valid_period"):
        _fail("missing_valid_period", "typed extension value requires valid_period")
    vp = value["valid_period"]
    if isinstance(vp, dict) and not vp.get("unknown"):
        validate_interval(vp.get("start", vp.get("valid_from")), vp.get("end", vp.get("valid_to")),
                          bool(vp.get("open_start", vp.get("valid_from_open", False))),
                          bool(vp.get("open_end", vp.get("valid_to_open", False))))
    typed_cols = ["value_text", "value_integer", "value_decimal", "value_boolean",
                  "value_date", "value_ref", "value_money", "value_interval"]
    present = [c for c in typed_cols if value.get(c) is not None]
    if len(present) != 1:
        _fail("invalid_typed_value", "exactly one typed value column must be set")
    ctype = definition.get("conceptual_type")
    mapping = {
        "text": {"value_text"}, "integer": {"value_integer"}, "quantity": {"value_integer", "value_decimal"},
        "decimal": {"value_decimal"}, "boolean": {"value_boolean"}, "date": {"value_date"},
        "reference": {"value_ref"}, "money": {"value_money"}, "date_interval": {"value_interval"},
        "workload": {"value_decimal", "value_integer"},
    }
    if ctype in mapping and present[0] not in mapping[ctype]:
        _fail("type_mismatch", f"{present[0]} not allowed for {ctype}: allowed {sorted(mapping[ctype])}")
    if ctype in {"quantity", "integer", "decimal", "money"}:
        if not _nonempty_str(value.get("unit")):
            _fail("missing_unit", f"{ctype} extension value requires unit")
    if definition.get("unit"):
        if value.get("unit") != definition.get("unit"):
            _fail("unit_mismatch", f"unit {value.get('unit')!r} != definition unit {definition.get('unit')!r}")
    # cardinality / duplicate enforcement
    card = definition.get("cardinality", "1")
    if existing_values:
        sup_ref = value.get("supersedes_value_ref") or value.get("supersedes_ref")
        active_existing = []
        for ex in existing_values:
            if ex is value:
                continue
            if ex.get("extension_definition_ref") not in {def_id, definition.get("extension_key")}:
                continue
            ex_owner = ex.get("owner_row_ref") or ex.get("owner_ref")
            ex_comp = ex.get("owner_component") or (ex_owner.split(":", 1)[0] if isinstance(ex_owner, str) and ":" in ex_owner else None)
            if ex_comp != owner_component or ex_owner != (owner_row if owner_row is not None else owner_ref):
                continue
            if ex.get("status") in {"superseded", "retracted"}:
                continue
            if sup_ref and (ex.get("id") == sup_ref or ex.get("extension_definition_ref") == sup_ref):
                continue
            if ex.get("id") == value.get("id") and ex.get("status") == value.get("status"):
                _fail("duplicate_extension_value", "identical active extension value")
            active_existing.append(ex)
        if card in {"1", "0..1"} and active_existing:
            _fail("cardinality_violation", f"single-valued extension {definition.get('extension_key')} already has active value")
    return value


# --- Publication / release guards ----------------------------------------
def validate_release(release: dict) -> dict:
    if not isinstance(release, dict):
        _fail("invalid_release", "release must be object")
    for fld in ("id", "release_key", "scope_org_ref", "manifest_digest"):
        if not _nonempty_str(release.get(fld)):
            _fail(f"missing_release_{fld}", f"required {fld}")
    if not _is_sha256(release.get("manifest_digest")):
        _fail("invalid_manifest_digest", "manifest_digest must be lowercase sha256 hex")
    if release.get("status") not in ALLOWED_RELEASE_STATUSES:
        _fail("invalid_release_status", repr(release.get("status")))
    if release.get("created_at") is None:
        _fail("missing_release_created_at", "created_at required")
    _parse_dt(release.get("created_at"), "created_at")
    return release


def validate_release_transition(old_status: str, new_status: str) -> str:
    if old_status not in ALLOWED_RELEASE_STATUSES:
        _fail("invalid_release_status", repr(old_status))
    if new_status == "active":
        _fail("invalid_release_transition", "active is derived from activation, not a mutable release status")
    if new_status not in ALLOWED_RELEASE_STATUSES:
        _fail("invalid_release_status", repr(new_status))
    allowed = RELEASE_TRANSITIONS.get(old_status, set())
    if new_status != old_status and new_status not in allowed:
        _fail("invalid_release_transition", f"{old_status} -> {new_status}")
    return new_status


def validate_release_update(old: dict, new: dict) -> dict:
    old_checked = validate_release(old)
    new_checked = validate_release(new)
    if old_checked["id"] != new_checked["id"]:
        _fail("release_id_immutable", "release id cannot change")
    if old_checked.get("release_key") != new_checked.get("release_key"):
        _fail("release_immutable", "release_key immutable")
    if old_checked.get("status") != "draft":
        for fld in RELEASE_CONTENT_FIELDS:
            if old_checked.get(fld) != new_checked.get(fld):
                _fail("release_immutable", f"{fld} immutable after validation")
    validate_release_transition(old_checked["status"], new_checked["status"])
    if old_checked.get("status") != "draft" and new_checked.get("status") == "draft":
        _fail("invalid_release_transition", "cannot return to draft")
    return new_checked


def manifest_digest(entries: list[dict]) -> str:
    canonical_entries = []
    for e in sorted(entries, key=lambda x: (str(x.get("component_id", "")),
                                            str(x.get("row_version_ref", x.get("row_ref", ""))),
                                            str(x.get("scope_org_ref", "")))):
        refs = e.get("references") or []
        ref_keys = sorted(
            (r.get("component_id"), r.get("row_version_ref") or r.get("row_ref")) if isinstance(r, dict) else (None, str(r))
            for r in refs
        )
        canonical_entries.append({
            "component_id": e.get("component_id"),
            "row_version_ref": e.get("row_version_ref", e.get("row_ref")),
            "scope_org_ref": e.get("scope_org_ref"),
            "content_digest": e.get("content_digest"),
            "entry_schema_version": e.get("entry_schema_version"),
            "required": bool(e.get("required")),
            "references": ref_keys,
        })
    return hashlib.sha256(_canonical_json(canonical_entries).encode("utf-8")).hexdigest()


def validate_release_manifest(entries: list[dict], *, required_components: Iterable[str] | None = None,
                              component_registry: Iterable[str] | None = None,
                              component_schemas: dict | None = None) -> dict:
    if not isinstance(entries, list) or len(entries) == 0:
        _fail("manifest_incomplete", "manifest entries required")
    seen = set()
    component_ids = set()
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            _fail("manifest_invalid_entry", f"entry {i} must be object")
        for fld in ("component_id", "row_version_ref", "scope_org_ref",
                    "content_digest", "entry_schema_version"):
            if not _nonempty_str(e.get(fld)) and not (fld == "row_version_ref" and _nonempty_str(e.get("row_ref"))):
                _fail("manifest_incomplete", f"entry {i} missing {fld}")
        if not _is_sha256(e.get("content_digest")):
            _fail("invalid_content_digest", f"entry {i} content_digest must be sha256 hex")
        if not isinstance(e.get("required"), bool):
            _fail("manifest_incomplete", f"entry {i} required boolean missing")
        key = (e.get("component_id"), e.get("row_version_ref", e.get("row_ref")), e.get("scope_org_ref"))
        if key in seen:
            _fail("manifest_duplicate_entry", f"duplicate manifest entry {key}")
        seen.add(key)
        component_ids.add(e.get("component_id"))
    if component_registry is not None:
        registry = set(component_registry)
        unknown = sorted(component_ids - registry)
        if unknown:
            _fail("manifest_unknown_component", f"unknown components in manifest: {unknown}")
    if component_schemas:
        for e in entries:
            key = e.get("component_id")
            if key in component_schemas and e.get("entry_schema_version") != component_schemas[key]:
                _fail("manifest_schema_mismatch", f"{key} schema version mismatch")
    if required_components is not None:
        missing = sorted(set(required_components) - component_ids)
        if missing:
            _fail("manifest_incomplete", f"missing required components: {missing}")
    # reference closure: every intra-manifest reference must resolve
    entry_keys = {(e.get("component_id"), e.get("row_version_ref", e.get("row_ref"))) for e in entries}
    all_refs = []
    for e in entries:
        refs = e.get("references") or []
        if not isinstance(refs, list):
            _fail("manifest_reference_not_closed", "references must be list")
        for r in refs:
            if isinstance(r, dict):
                rk = (r.get("component_id"), r.get("row_version_ref", r.get("row_ref")))
            else:
                rk = (e.get("component_id"), str(r))
            all_refs.append(rk)
            if rk not in entry_keys:
                _fail("manifest_reference_not_closed", f"unresolved manifest reference {rk}")
    return {"entries_count": len(entries), "component_ids": sorted(component_ids),
            "required_components_present": sorted(set(required_components or []) & component_ids),
            "references_checked": len(all_refs), "manifest_digest": manifest_digest(entries)}


def validate_release_validation(validation: dict, *, release: dict | None = None,
                                entries: list[dict] | None = None,
                                required_components: Iterable[str] | None = None,
                                component_registry: Iterable[str] | None = None,
                                now: Any = None) -> dict:
    if not isinstance(validation, dict):
        _fail("invalid_release_validation", "validation must be object")
    for fld in ("release_ref", "manifest_digest", "validation_status", "validator_version",
                "validated_at", "actor_ref", "decision_ref"):
        if not _nonempty_str(validation.get(fld)):
            _fail(f"missing_validation_{fld}", f"required {fld}")
    status = validation["validation_status"]
    if status not in {"passed", "failed", "revoked"}:
        _fail("invalid_validation_status", repr(status))
    if not _is_sha256(validation.get("manifest_digest")):
        _fail("invalid_manifest_digest", "validation manifest_digest must be sha256 hex")
    checked_at = _parse_dt(validation.get("validated_at"), "validated_at")
    if now is not None:
        now_dt = _parse_dt(now, "now")
        if checked_at > now_dt:
            _fail("validation_time_in_future", "validated_at after now")
    checks = validation.get("checks")
    if not isinstance(checks, list) or len(checks) == 0:
        _fail("missing_validation_checks", "checks non-empty list required")
    errors = validation.get("errors")
    if not isinstance(errors, list):
        _fail("missing_validation_errors", "errors list required")
    mec = validation.get("manifest_entry_count")
    rcc = validation.get("required_component_count")
    if not isinstance(mec, int) or isinstance(mec, bool) or mec < 1:
        _fail("invalid_validation_count", "manifest_entry_count must be >=1")
    if not isinstance(rcc, int) or isinstance(rcc, bool) or rcc < 0:
        _fail("invalid_validation_count", "required_component_count must be >=0")
    if release is not None:
        validate_release(release)
        if validation["release_ref"] != release["id"]:
            _fail("validation_release_mismatch", "release_ref mismatch")
        if validation["manifest_digest"] != release["manifest_digest"]:
            _fail("validation_manifest_mismatch", "validation digest != release manifest_digest")
    if entries is not None:
        info = validate_release_manifest(entries, required_components=required_components,
                                         component_registry=component_registry)
        if validation["manifest_digest"] != info["manifest_digest"]:
            _fail("validation_manifest_mismatch", "validation digest != recomputed manifest digest")
        if mec != info["entries_count"]:
            _fail("validation_count_mismatch", "manifest_entry_count mismatch")
        if required_components is not None and rcc != len(set(required_components)):
            _fail("validation_count_mismatch", "required_component_count mismatch")
    if status == "passed":
        if errors:
            _fail("validation_passed_with_errors", "passed validation cannot carry errors")
        if validation.get("revoked_at") is not None:
            _fail("validation_revoked", "passed validation cannot be revoked")
        for chk in checks:
            if isinstance(chk, dict) and chk.get("status") not in {"ok", "passed", True}:
                _fail("validation_check_failed", f"check failed: {chk}")
    elif status == "revoked":
        if validation.get("revoked_at") in (None, ""):
            _fail("missing_revocation_time", "revoked validation requires revoked_at")
        _parse_dt(validation.get("revoked_at"), "revoked_at")
    return validation


def activate_release(existing_activations: list[dict], release: dict, channel: str, scope: str,
                     now: Any, *, validation: dict | None = None,
                     validations: list[dict] | None = None,
                     manifest_entries: list[dict] | None = None,
                     required_components: Iterable[str] | None = None,
                     component_registry: Iterable[str] | None = None) -> list[dict]:
    """Atomically switch activation; release content status must remain validated."""
    validate_release(release)
    if release.get("status") != "validated":
        _fail("release_not_validated", f"release status {release.get('status')!r} is not validated")
    if not _nonempty_str(channel) or not _nonempty_str(scope):
        _fail("missing_activation_scope", "channel and scope required")
    now_dt = _parse_dt(now, "activated_at")
    if manifest_entries is None:
        _fail("manifest_incomplete", "manifest entries required for activation validation")
    info = validate_release_manifest(manifest_entries, required_components=required_components,
                                     component_registry=component_registry)
    if info["manifest_digest"] != release["manifest_digest"]:
        _fail("digest_mismatch", "manifest_digest differs from manifest entries")
    candidates = []
    if validations:
        candidates = [v for v in validations
                      if v.get("release_ref") == release.get("id")
                      and v.get("manifest_digest") == release.get("manifest_digest")]
        if not candidates:
            _fail("validation_missing", "no validation for release manifest digest")
        latest = sorted(candidates, key=lambda v: (_parse_dt(v.get("validated_at"), "validated_at"),
                                                   str(v.get("id", ""))))[-1]
        if validation is not None and validation.get("id") and latest.get("id") != validation.get("id"):
            _fail("validation_superseded", "provided validation is not the latest for manifest digest")
        if validation is None:
            validation = latest
        elif latest.get("id") == validation.get("id"):
            validation = latest
    if validation is None:
        _fail("validation_missing", "passed validation record required")
    validate_release_validation(validation, release=release, entries=manifest_entries,
                                required_components=required_components,
                                component_registry=component_registry, now=now_dt)
    if validation.get("validation_status") != "passed":
        _fail("validation_not_passed", f"validation status {validation.get('validation_status')!r}")
    if validation.get("revoked_at") is not None:
        _fail("validation_revoked", "validation revoked")
    active = [a for a in existing_activations
              if a.get("channel") == channel and a.get("scope") == scope and a.get("status") == "active"]
    if len(active) > 1:
        _fail("multiple_active_releases", "one active per channel/scope violated")
    if any(a.get("release_ref") == release.get("id") for a in active):
        _fail("already_active", "release already active for channel/scope")
    new_list = []
    for a in existing_activations:
        if a.get("channel") == channel and a.get("scope") == scope and a.get("status") == "active":
            b = dict(a)
            if b.get("activated_at"):
                _parse_dt(b["activated_at"], "activated_at")
            b["status"] = "completed"
            b["deactivated_at"] = now_dt.isoformat()
            new_list.append(b)
        else:
            new_list.append(dict(a))
    act_id = f"act-{len(existing_activations)+1}"
    new_list.append({
        "activation_id": act_id,
        "id": act_id,
        "release_ref": release.get("id") or release.get("release_key"),
        "channel": channel, "scope": scope,
        "status": "active", "activated_at": now_dt.isoformat(),
        "manifest_digest": release["manifest_digest"],
        "validation_ref": validation.get("id") or validation.get("validation_ref"),
    })
    return new_list


# --- External identifier overlap classification --------------------------
def _period_relation(a: dict, b: dict) -> tuple[str, bool]:
    pa = _period_bounds(a)
    pb = _period_bounds(b)
    if pa["unknown"] or pb["unknown"]:
        return ("unknown", True)
    try:
        af = _parse_date(pa["from"], "valid_from") if pa["from"] not in (None, "") else None
        at = _parse_date(pa["to"], "valid_to") if pa["to"] not in (None, "") else None
        bf = _parse_date(pb["from"], "valid_from") if pb["from"] not in (None, "") else None
        bt = _parse_date(pb["to"], "valid_to") if pb["to"] not in (None, "") else None
    except GuardError:
        return ("unknown", True)
    if (af is None and not pa["open_from"]) or (at is None and not pa["open_to"]):
        return ("unknown", True)
    if (bf is None and not pb["open_from"]) or (bt is None and not pb["open_to"]):
        return ("unknown", True)
    # empty interval (start == end) never overlaps
    if af is not None and at is not None and af == at:
        return ("disjoint", False)
    if bf is not None and bt is not None and bf == bt:
        return ("disjoint", False)
    # both half-open, open ends represented by None with explicit flag
    if at is not None and bf is not None and at <= bf:
        return ("disjoint", False)
    if bt is not None and af is not None and bt <= af:
        return ("disjoint", False)
    if af is not None and bf is not None and af == bf and at == bt and pa["open_from"] == pb["open_from"] and pa["open_to"] == pb["open_to"]:
        return ("equal", True)
    return ("overlap", True)


def classify_external_identifier_overlap(new_record: dict, existing_records: Iterable[dict]) -> dict:
    for f in ("scheme", "issuer", "entity_type", "value", "organization_scope"):
        if not _nonempty_str(new_record.get(f)):
            _fail("invalid_external_identifier_scope", f"required scope field {f}")
    key_fields = ("scheme", "issuer", "entity_type", "value", "organization_scope")
    same_scope = []
    for ex in existing_records:
        if all(ex.get(f) == new_record.get(f) for f in key_fields):
            if ex.get("status") in {"revoked", "inactive"}:
                continue
            same_scope.append(ex)
    if not same_scope:
        return {"classification": "new_scope", "accepted": True, "action": "create", "conflict": False}
    resolution = new_record.get("resolution") if isinstance(new_record.get("resolution"), dict) else None
    decision_ref = new_record.get("resolution_decision_ref")
    if resolution and resolution.get("kind") == "editorial_overlap":
        if not _nonempty_str(resolution.get("decision_ref")):
            _fail("missing_overlap_decision", "editorial_overlap requires decision_ref")
        decision_ref = resolution.get("decision_ref")
    # 1) idempotent duplicate exact same row/content+period
    for ex in same_scope:
        rel, _ = _period_relation(new_record, ex)
        if rel == "equal":
            if ex.get("id") is not None and ex.get("id") == new_record.get("id"):
                return {"classification": "idempotent_duplicate", "accepted": True,
                        "action": "replay", "existing_ref": ex.get("id"), "conflict": False}
            if ex.get("content_digest") and ex.get("content_digest") == new_record.get("content_digest"):
                return {"classification": "idempotent_duplicate", "accepted": True,
                        "action": "replay", "existing_ref": ex.get("id"), "conflict": False}
    # 2) overlaps and unknown periods take precedence over disjoint reuse
    for ex in sorted(same_scope, key=lambda e: str(e.get("id", ""))):
        rel, _ = _period_relation(new_record, ex)
        if rel == "unknown":
            if decision_ref:
                return {"classification": "editorial_overlap_allowed", "accepted": True,
                        "action": "require_decision", "existing_ref": ex.get("id"), "decision_ref": decision_ref}
            return {"classification": "review_required_unknown_period", "accepted": False,
                    "action": "review", "existing_ref": ex.get("id"), "conflict": False}
        if rel in {"equal", "overlap"}:
            if decision_ref:
                return {"classification": "editorial_overlap_allowed", "accepted": True,
                        "action": "accept_with_decision", "existing_ref": ex.get("id"),
                        "decision_ref": decision_ref}
            cls = "overlap_different_entity_conflict" if ex.get("entity_ref") != new_record.get("entity_ref") else "overlap_conflict"
            return {"classification": cls, "accepted": False,
                    "action": "reject_or_editorial_decision", "existing_ref": ex.get("id"), "conflict": True}
    # 3) all same-scope existing periods are disjoint
    for ex in sorted(same_scope, key=lambda e: str(e.get("id", ""))):
        if ex.get("entity_ref") != new_record.get("entity_ref"):
            return {"classification": "reuse_after_period", "accepted": True,
                    "action": "create_candidate_not_merge", "existing_ref": ex.get("id"),
                    "existing_entity_ref": ex.get("entity_ref"), "conflict": False}
    return {"classification": "disjoint_new", "accepted": True, "action": "create", "conflict": False}


def validate_external_identifier_registration(new_record: dict, existing_records: Iterable[dict]) -> dict:
    result = classify_external_identifier_overlap(new_record, existing_records)
    if result["classification"] in {"overlap_conflict", "overlap_different_entity_conflict"}:
        _fail("overlap_conflict", f"external identifier overlap requires editorial decision (existing={result.get('existing_ref')})")
    if result["classification"] == "review_required_unknown_period":
        _fail("overlap_unknown_review_required", "unknown period boundary prevents proving disjoint/overlap")
    if result["classification"] == "editorial_overlap_allowed" and not _nonempty_str(result.get("decision_ref")):
        _fail("missing_overlap_decision", "editorial overlap requires decision_ref")
    return result


def projection_is_fresh(projection: dict, source_digest: str, authorization_version: str) -> bool:
    if projection.get("status") != "fresh":
        return False
    if projection.get("source_digest") != source_digest:
        return False
    if projection.get("authorization_version") != authorization_version:
        return False
    return True
