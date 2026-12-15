# -*- coding: utf-8 -*-
"""Independent reference oracle for ADM-008/ADM-009/ADM-010 place aggregation.

This module is implementation-neutral and intentionally small.  It demonstrates
that the conceptual rules are precise enough to distinguish exact sums,
partial lower bounds, indeterminate/unknown intersections, conflicts and zero.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable


def _known_quantity(a: dict) -> tuple[bool, int | None]:
    q = a.get("quantity")
    if isinstance(q, dict):
        status = q.get("status")
        if status == "known":
            val = q.get("value")
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise ValueError("known quantity must be a non-negative integer")
            return True, val
        return False, None
    if isinstance(q, int) and not isinstance(q, bool) and q >= 0:
        return True, q
    if q is None:
        return False, None
    raise ValueError(f"unsupported quantity shape: {q!r}")


def _active(a: dict, as_of: str | None) -> bool:
    if as_of is None:
        return True
    vf = a.get("valid_from")
    vt = a.get("valid_to")
    if vf and as_of < vf:
        return False
    if vt and as_of >= vt:  # [from, to)
        return False
    return True


def _is_accepted(a: dict) -> bool:
    # ADM-008.status: draft|accepted|disputed|retracted.  Only accepted
    # assertions may contribute to a canonical sum; a typo/unknown status is
    # excluded and must not silently become an accepted value.
    return a.get("status", "accepted") == "accepted"


def _scope_key(a: dict) -> tuple:
    return (
        a.get("target_scope_type", ""),
        tuple(sorted(a.get("target_refs", []))),
        a.get("funding_type_ref") or "",
        a.get("quota_type_ref") or "",
    )


def _targets_intersect(a: dict, b: dict) -> bool:
    ta = set(a.get("target_refs", []))
    tb = set(b.get("target_refs", []))
    if ta & tb:
        return True
    # same scope without explicit targets also intersects
    return _scope_key(a) == _scope_key(b)


def _overlap_lookup(overlaps: Iterable[dict]) -> dict[tuple[str, str], str]:
    out = {}
    for o in overlaps:
        kind = o.get("overlap_kind", "unknown")
        a = o.get("allocation_a_ref") or o.get("a")
        b = o.get("allocation_b_ref") or o.get("b")
        out[(a, b)] = kind
        out[(b, a)] = kind
    return out


def aggregate_places(allocations: list[dict], query: dict, overlaps: list[dict] | None = None) -> dict:
    """Aggregate places for a query.

    query keys: target_ids (set/list), as_of (optional), funding_type_ref/quota_type_ref
    (optional filters), scope_type (optional).  Returns a structured result with
    status exact|partial_lower_bound|indeterminate|conflict|not_applicable.
    """
    overlaps = overlaps or []
    q_targets = set(query.get("target_ids", []))
    q_scope = query.get("scope_key")
    as_of = query.get("as_of")
    q_funding = query.get("funding_type_ref")
    q_quota = query.get("quota_type_ref")

    # deduplicate by allocation id; repeated links/details cannot duplicate places
    by_id = {}
    for a in allocations:
        aid = a.get("id") or a.get("allocation_id")
        if not aid:
            raise ValueError("allocation requires id")
        if aid in by_id:
            # Repeated representation of the same allocation is idempotent only
            # when the canonical payload agrees.  Conflicting duplicate IDs are
            # a conflict, never "first one wins".
            old = by_id[aid]
            comparable = ("quantity", "quantity_semantics", "distribution_kind", "target_scope_type", "target_refs", "status")
            if any(old.get(k) != a.get(k) for k in comparable):
                return {"status": "conflict", "value": None, "lower_bound": None, "included": [aid], "excluded": [], "reasons": ["duplicate_allocation_id_conflicting"]}
            continue
        by_id[aid] = a

    included_ids: list[str] = []
    excluded: list[dict] = []
    reasons: list[str] = []
    for aid, a in sorted(by_id.items()):
        if not _is_accepted(a):
            excluded.append({"id": aid, "reason": "status_not_accepted"})
            continue
        if not _active(a, as_of):
            excluded.append({"id": aid, "reason": "outside_valid_period"})
            continue
        if q_funding is not None and (a.get("funding_type_ref") or "") != q_funding:
            excluded.append({"id": aid, "reason": "funding_mismatch"})
            continue
        if q_quota is not None and (a.get("quota_type_ref") or "") != q_quota:
            excluded.append({"id": aid, "reason": "quota_mismatch"})
            continue
        if query.get("scope_type") and a.get("target_scope_type") != query.get("scope_type"):
            excluded.append({"id": aid, "reason": "scope_type_mismatch"})
            continue
        match = False
        if q_scope is not None and _scope_key(a) == q_scope:
            match = True
        if q_targets & set(a.get("target_refs", [])):
            match = True
        if not q_targets and q_scope is None:
            match = True
        if not match:
            excluded.append({"id": aid, "reason": "target_mismatch"})
            continue
        included_ids.append(aid)

    if not included_ids:
        return {
            "status": "not_applicable",
            "value": None,
            "lower_bound": None,
            "included": [],
            "excluded": excluded,
            "reasons": ["no_matching_allocation"],
        }

    allocated = {aid: by_id[aid] for aid in included_ids}
    qty: dict[str, tuple[bool, int | None]] = {aid: _known_quantity(a) for aid, a in allocated.items()}
    overlap_map = _overlap_lookup(overlaps)

    # 1. Conflict detection between same-scope active official assertions.
    # Two different values for the same scope and same semantics are a conflict unless
    # one is a child component of the other or an explicit overlap/subset relation says otherwise.
    scope_groups: dict[tuple, list[str]] = {}
    for aid, a in allocated.items():
        if a.get("distribution_kind") in {"child_allocation", "quota_component"}:
            continue
        scope_groups.setdefault(_scope_key(a), []).append(aid)
    for key, ids in scope_groups.items():
        if len(ids) > 1:
            known = [(aid, qty[aid][1]) for aid in ids if qty[aid][0]]
            distinct = {v for _, v in known}
            if len(distinct) > 1:
                return {
                    "status": "conflict",
                    "value": None,
                    "lower_bound": None,
                    "included": sorted(ids),
                    "excluded": excluded,
                    "reasons": ["conflicting_quantities_for_same_scope"],
                }
            # same value repeated for same scope: count once (de-duplicate) below

    # de-duplicate identical same-scope claims with same known value (or both unknown)
    canonical_scope = {}
    suppressed: dict[str, str] = {}
    for key, ids in scope_groups.items():
        if len(ids) <= 1:
            continue
        ids = sorted(ids)
        # if all same known value, keep first; suppress others as duplicate
        if all(qty[i][0] for i in ids) and len({qty[i][1] for i in ids}) == 1:
            for i in ids[1:]:
                suppressed[i] = "duplicate_same_scope_value"

    # 2. Parent/child and total/component handling.
    # Children/components are NOT added when their parent total is included.
    for aid in list(allocated):
        a = allocated[aid]
        if a.get("distribution_kind") in {"child_allocation"} or a.get("quantity_semantics") == "quota_component":
            parent = a.get("parent_allocation_ref") or a.get("parent")
            if parent and parent in allocated:
                suppressed[aid] = "child_or_component_of_included_parent"
    # If parent total is present with children summing more than parent, conflict.
    parents: dict[str, list[str]] = {}
    for aid, a in allocated.items():
        parent = a.get("parent_allocation_ref") or a.get("parent")
        if parent:
            parents.setdefault(parent, []).append(aid)
    for parent, children in parents.items():
        if parent in allocated and qty[parent][0]:
            known_children = [qty[c][1] for c in children if qty[c][0]]
            if known_children and sum(known_children) > qty[parent][1]:
                return {
                    "status": "conflict",
                    "value": None,
                    "lower_bound": None,
                    "included": sorted([parent] + children),
                    "excluded": excluded,
                    "reasons": ["children_sum_exceeds_parent_total"],
                }

    # 3. Overlap / intersection handling among active non-suppressed allocations.
    active = [aid for aid in sorted(allocated) if aid not in suppressed]
    for i, a_id in enumerate(active):
        for b_id in active[i + 1:]:
            a, b = allocated[a_id], allocated[b_id]
            if not _targets_intersect(a, b):
                continue
            kind = overlap_map.get((a_id, b_id))
            if kind == "disjoint":
                continue
            if kind == "equal":
                # same places: de-duplicate if same value; conflict if different
                if qty[a_id][0] and qty[b_id][0] and qty[a_id][1] != qty[b_id][1]:
                    return {"status": "conflict", "value": None, "lower_bound": None, "included": active, "excluded": excluded, "reasons": ["equal_overlap_different_values"]}
                suppressed[b_id] = "equal_overlap"
                continue
            if kind == "subset":
                # Resolve the direction relative to the overlap entry's own a/b
                # orientation; IDs in the oracle's loop are lexicographic, not
                # necessarily the same order as the assertion.
                if qty[a_id][0] and qty[b_id][0]:
                    if qty[a_id][1] == qty[b_id][1]:
                        suppressed[b_id] = "subset_equal_value"
                    else:
                        direction = None
                        for o in overlaps:
                            oa = o.get("allocation_a_ref") or o.get("a")
                            ob = o.get("allocation_b_ref") or o.get("b")
                            if oa == a_id and ob == b_id:
                                direction = o.get("subset_direction")
                                break
                            if oa == b_id and ob == a_id:
                                d = o.get("subset_direction")
                                direction = {"a_subset_b": "b_subset_a", "b_subset_a": "a_subset_b"}.get(d, d)
                                break
                        if direction == "a_subset_b":
                            suppressed[a_id] = "subset_of_superset"
                        elif direction == "b_subset_a":
                            suppressed[b_id] = "subset_of_superset"
                        else:
                            return {"status": "indeterminate", "value": None, "lower_bound": None, "included": active, "excluded": excluded, "reasons": ["subset_direction_unknown"]}
                        continue
                return {"status": "indeterminate", "value": None, "lower_bound": None, "included": active, "excluded": excluded, "reasons": ["subset_with_unknown_quantity"]}
            # partial or unknown overlap (including missing assertion) blocks exact sum
            return {
                "status": "indeterminate",
                "value": None,
                "lower_bound": None,
                "included": active,
                "excluded": excluded,
                "reasons": [f"overlap_{kind or 'unknown'}_blocks_sum"],
            }

    active = [aid for aid in active if aid not in suppressed]
    known_values = [qty[aid][1] for aid in active if qty[aid][0]]
    unknown_ids = [aid for aid in active if not qty[aid][0]]
    if unknown_ids:
        if known_values:
            return {
                "status": "partial_lower_bound",
                "value": None,
                "lower_bound": sum(known_values),
                "included": active,
                "excluded": excluded + [{"id": x, "reason": "quantity_unknown"} for x in unknown_ids] + [{"id": k, "reason": v} for k, v in sorted(suppressed.items())],
                "reasons": ["some_included_allocations_have_unknown_quantity"],
            }
        return {
            "status": "indeterminate",
            "value": None,
            "lower_bound": None,
            "included": active,
            "excluded": excluded + [{"id": x, "reason": "quantity_unknown"} for x in unknown_ids],
            "reasons": ["all_included_allocations_have_unknown_quantity"],
        }

    value = sum(qty[aid][1] for aid in active)
    return {
        "status": "exact",
        "value": value,
        "lower_bound": value,
        "included": active,
        "excluded": excluded + [{"id": k, "reason": v} for k, v in sorted(suppressed.items())],
        "reasons": [],
    }
