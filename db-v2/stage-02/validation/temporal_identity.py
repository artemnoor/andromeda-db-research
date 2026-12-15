# -*- coding: utf-8 -*-
"""Executable reference helpers for temporal questions and identity changes."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any


def _d(value: Any) -> date | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _within(valid_from: Any, valid_to: Any, as_of: date, open_start: bool = False, open_end: bool = False) -> bool | None:
    vf, vt = _d(valid_from), _d(valid_to)
    if vf is None and not open_start:
        return None  # unknown start is not "from the beginning"
    if vt is None and not open_end:
        return None  # unknown end is not "forever"
    if vf is not None and as_of < vf:
        return False
    if vt is not None and as_of >= vt:
        return False
    return True


def interval_valid(valid_from: Any, valid_to: Any) -> bool:
    vf, vt = _d(valid_from), _d(valid_to)
    if vf is not None and vt is not None and vf > vt:
        return False
    return True


def value_at(assertions: list[dict], as_of: str) -> dict:
    """Question 1: what was in force on a date?"""
    d = _d(as_of)
    applicable = []
    unknown_period = []
    for a in assertions:
        if a.get("status") in {"retracted", "rejected", "draft", "superseded"}:
            continue
        w = _within(a.get("valid_from"), a.get("valid_to"), d, bool(a.get("open_start")), bool(a.get("open_end")))
        if w is True:
            applicable.append(a)
        elif w is None:
            unknown_period.append(a)
    if not applicable:
        if unknown_period:
            return {"status": "unknown", "value": None, "candidates": [x.get("value") for x in unknown_period], "reason": "valid_period_unknown"}
        return {"status": "unknown", "value": None, "candidates": [], "reason": "no_valid_assertion"}
    vals = {str(a.get("value")) for a in applicable}
    if len(vals) > 1:
        return {"status": "contradictory", "value": None, "candidates": [a.get("value") for a in applicable], "assertions": [a.get("id") for a in applicable]}
    accepted = [a for a in applicable if a.get("status", "accepted") == "accepted"]
    if not accepted:
        return {"status": "unverified", "value": applicable[0].get("value"), "candidates": [a.get("value") for a in applicable]}
    return {"status": "known", "value": accepted[0].get("value"), "assertions": [a.get("id") for a in accepted]}


def known_at(records: list[dict], as_of: str, known_field: str = "recorded_at") -> list[dict]:
    """Question 2: what was known to Andromeda on a date?"""
    d = _d(as_of)
    out = []
    for r in records:
        ts = r.get(known_field) or r.get("observed_at") or r.get("created_at")
        if not ts:
            continue
        td = _d(ts)
        if td is not None and td <= d:
            out.append(r)
    return out


def published_at(publications: list[dict], as_of: str) -> list[dict]:
    """Question 3: what was published on a date?"""
    d = _d(as_of)
    out = []
    for p in publications:
        pd = _d(p.get("published_at"))
        if pd is None or pd > d:
            continue
        rd = _d(p.get("retracted_at"))
        if rd is not None and rd <= d:
            continue
        out.append(p)
    return out


def history(records: list[dict], sort_field: str = "recorded_at") -> list[dict]:
    """Question 4: how did information change after correction?"""
    return sorted(records, key=lambda r: (r.get(sort_field) or "", r.get("id", "")))


def retro_correct(records: list[dict], correction: dict) -> list[dict]:
    """Append a correction version without erasing history."""
    new = dict(correction)
    existing = [r.get("version") for r in records if isinstance(r.get("version"), int)]
    new.setdefault("version", (max(existing) + 1) if existing else 1)
    return list(records) + [new]


def dedupe_observations(records: list[dict]) -> list[dict]:
    """The same complete artifact/locator/dataset/method/time is one observation.

    Incomplete observations are never silently collapsed, because missing keys
    would make unrelated records look identical.
    """
    seen = set()
    out = []
    for r in records:
        key = (r.get("artifact"), r.get("fragment"), r.get("dataset"), r.get("method"), r.get("observed_at"))
        if not all(key):
            out.append(r)
            continue
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def candidate_match(target_id: str, candidate_ref: str, method: str, evidence: list | None = None, decision: str | None = None) -> dict:
    """Name/code/model similarity yields only a candidate unless evidenced and decided."""
    evidence = evidence or []
    if decision and evidence:
        return {"target_ref": target_id, "candidate_ref": candidate_ref, "match_status": "confirmed", "method": method, "evidence_refs": evidence, "decision_ref": decision}
    return {"target_ref": target_id, "candidate_ref": candidate_ref, "match_status": "proposed", "method": method, "evidence_refs": evidence, "decision_ref": None, "auto_merged": False}


def apply_identity_change(entities: dict, change: dict) -> dict:
    """Apply merge/split/unmerge/rename/recode with history; never destroys old IDs."""
    import copy
    state = copy.deepcopy(entities)
    history_list = state.setdefault("_history", [])
    kind = change.get("change_kind")
    if not change.get("decision_ref"):
        raise ValueError("IDENTITY_CHANGE_REQUIRES_DECISION")
    if kind == "merge":
        srcs = change.get("source_refs", [])
        tgt = (change.get("target_refs") or [None])[0]
        if len(srcs) < 2 or not tgt:
            raise ValueError("MERGE_REQUIRES_TWO_SOURCES_AND_TARGET")
        history_list.append({"change": change, "before": {k: copy.deepcopy(state.get(k)) for k in srcs}, "target_before": copy.deepcopy(state.get(tgt))})
        for s in srcs:
            obj = state.get(s)
            if obj is not None:
                obj["status"] = "merged"
                obj["merged_into"] = tgt
        return state
    if kind == "unmerge":
        # restore from the latest merge history entry matching target
        for h in reversed(history_list):
            ch = h.get("change", {})
            if ch.get("change_kind") == "merge" and (ch.get("target_refs") or [None])[0] in (change.get("target_refs") or [None]):
                for s, before in h.get("before", {}).items():
                    if before is not None:
                        state[s] = before
                if h.get("target_before") is not None:
                    tgt = (ch.get("target_refs") or [None])[0]
                    state[tgt] = h["target_before"]
                history_list.append({"change": change, "restored": h.get("change", {}).get("source_refs", [])})
                return state
        raise ValueError("UNMERGE_NO_MATCHING_MERGE")
    if kind == "split":
        src = change.get("source_refs", [None])[0]
        targets = change.get("target_refs", [])
        if not src or len(targets) < 2:
            raise ValueError("SPLIT_REQUIRES_SOURCE_AND_TARGETS")
        history_list.append({"change": change, "before": copy.deepcopy(state.get(src))})
        if state.get(src) is not None:
            state[src]["status"] = "split"
            state[src]["split_into"] = targets
        return state
    if kind in {"rename", "recode", "transfer"}:
        history_list.append({"change": change, "before": copy.deepcopy({k: state.get(k) for k in change.get("source_refs", [])})})
        for sid in change.get("source_refs", []):
            obj = state.get(sid)
            if obj is None:
                continue
            if kind == "rename":
                if change.get("new_name") is not None:
                    obj.setdefault("previous_names", []).append(obj.get("name"))
                    obj["name"] = change["new_name"]
            elif kind == "recode":
                if change.get("new_code") is not None:
                    obj.setdefault("previous_codes", []).append(obj.get("code"))
                    obj["code"] = change["new_code"]
            elif kind == "transfer":
                if change.get("new_owner_ref") is not None:
                    obj.setdefault("previous_owner_refs", []).append(obj.get("owner_ref"))
                    obj["owner_ref"] = change["new_owner_ref"]
        return state
    raise ValueError(f"UNKNOWN_IDENTITY_CHANGE:{kind}")
