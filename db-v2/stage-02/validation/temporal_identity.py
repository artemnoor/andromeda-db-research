# -*- coding: utf-8 -*-
"""Executable reference for temporal semantics and identity operations.

Temporal contract
-----------------
* Validity periods are half-open ``[valid_from, valid_to)``; dates are
  sufficient for validity periods.  Start inclusive, end exclusive.  Equal
  bounds encode an empty (never active) period; they are not a malformed range.
* ``None`` is *not* “forever” or “from the beginning”.  Unknown boundaries are
  expressed by absence of a bound without ``open_start``/``open_end`` (or by
  ``unknown=True``).  An unbounded side is expressed only by an explicit
  ``open_start``/``open_end`` flag.
* Event times (source publication, observation, receipt, editorial decision,
  publication, retraction) are timezone-aware datetimes.  No function falls
  back from receipt/recorded time to observation or creation time.
* Historical status/decision/publication context is versioned, not rewritten.
  ``retro_correct`` appends a version; it never mutates prior statuses.
"""
from __future__ import annotations

import copy
import json
from datetime import date, datetime, time, timezone
from typing import Any

UNKNOWN_STATES = {
    "unknown",
    "not_stated",
    "not_applicable",
    "unverified",
    "extraction_failed",
    "withheld",
    "contradictory",
}
INACTIVE_STATUSES = {"retracted", "rejected", "draft", "withdrawn"}
CURRENT_INACTIVE = {"retracted", "rejected", "draft", "withdrawn", "superseded"}


def _d(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _ts(value: Any) -> datetime | None:
    """Parse a timezone-aware event timestamp.

    A plain date is accepted as midnight UTC for legacy fixtures, but the
    ordering guarantees only use the supplied precision; callers should supply
    full timestamps when multiple events can occur on the same day.
    """
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime.combine(value, time.min, tzinfo=timezone.utc)
    else:
        s = str(value)
        try:
            # Date-only ISO string -> midnight UTC; full timestamps must carry
            # an explicit offset or 'Z'.
            if len(s) == 10 and s[4] == "-" and s[7] == "-":
                d = date.fromisoformat(s)
                return datetime.combine(d, time.min, tzinfo=timezone.utc)
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("event datetime must be timezone-aware")
    return dt.astimezone(timezone.utc)


def interval_state(
    valid_from: Any,
    valid_to: Any,
    open_start: bool = False,
    open_end: bool = False,
    unknown: bool = False,
) -> dict:
    """Describe a validity interval without collapsing unknown to infinity."""
    if unknown:
        return {"valid": True, "empty": False, "state": "unknown", "start": "unknown", "end": "unknown"}
    vf_raw, vt_raw = valid_from, valid_to
    try:
        vf, vt = _d(vf_raw), _d(vt_raw)
    except Exception as e:
        return {"valid": False, "empty": False, "state": "invalid", "error": f"bad_date: {e}"}
    if vf_raw not in (None, "") and vf is None:
        return {"valid": False, "empty": False, "state": "invalid", "error": "bad_start"}
    if vt_raw not in (None, "") and vt is None:
        return {"valid": False, "empty": False, "state": "invalid", "error": "bad_end"}
    if vf is None and not open_start:
        start = "unknown"
    elif vf is None:
        start = "open"
    else:
        start = "known"
    if vt is None and not open_end:
        end = "unknown"
    elif vt is None:
        end = "open"
    else:
        end = "known"
    if vf is not None and vt is not None and vf > vt:
        return {"valid": False, "empty": False, "state": "invalid", "start": start, "end": end}
    empty = vf is not None and vt is not None and vf == vt
    state = "complete" if start == "known" and end == "known" else (
        "partial" if "unknown" in {start, end} else "open"
    )
    return {"valid": True, "empty": empty, "state": state, "start": start, "end": end}


def interval_valid(valid_from: Any, valid_to: Any, open_start: bool = False, open_end: bool = False, unknown: bool = False) -> bool:
    """True when no contradictory bounds exist.

    Unknown/absent bounds are not invalid by themselves; their semantics are
    reported by :func:`interval_state` and queries return ``unknown``.
    """
    return bool(interval_state(valid_from, valid_to, open_start, open_end, unknown)["valid"])


def _within(
    valid_from: Any,
    valid_to: Any,
    as_of: date,
    open_start: bool = False,
    open_end: bool = False,
    unknown: bool = False,
) -> bool | None:
    if unknown:
        return None
    try:
        vf, vt = _d(valid_from), _d(valid_to)
    except Exception:
        return None
    start_ok: bool | None
    if valid_from in (None, ""):
        start_ok = True if open_start else None
    elif vf is None:
        return None
    else:
        start_ok = as_of >= vf
    end_ok: bool | None
    if valid_to in (None, ""):
        end_ok = True if open_end else None
    elif vt is None:
        return None
    else:
        end_ok = as_of < vt  # half-open, end exclusive
    if start_ok is False or end_ok is False:
        return False
    if start_ok is True and end_ok is True:
        return True
    return None


def _period_of(record: dict) -> dict:
    """Extract validity fields from either flat or nested records."""
    if isinstance(record.get("valid_period"), dict):
        vp = record["valid_period"]
        if vp.get("unknown") is True:
            return {"valid_from": None, "valid_to": None, "open_start": False, "open_end": False, "unknown": True}
        return {
            "valid_from": vp.get("start", vp.get("valid_from")),
            "valid_to": vp.get("end", vp.get("valid_to")),
            "open_start": vp.get("open_start") is True,
            "open_end": vp.get("open_end") is True,
            "unknown": vp.get("unknown") is True,
        }
    return {
        "valid_from": record.get("valid_from"),
        "valid_to": record.get("valid_to"),
        "open_start": record.get("open_start") is True,
        "open_end": record.get("open_end") is True,
        "unknown": record.get("unknown") is True or record.get("period_status") in UNKNOWN_STATES,
    }


def _covers(record: dict, as_of: date) -> bool | None:
    p = _period_of(record)
    return _within(p["valid_from"], p["valid_to"], as_of, p["open_start"], p["open_end"], p["unknown"])


def _value_key(v: Any) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def _recorded_ts(record: dict) -> datetime | None:
    if "recorded_at" not in record:
        return None
    return _ts(record.get("recorded_at"))


def _status_history_at(record: dict, at: datetime | None) -> str:
    """Effective editorial status at knowledge time, preserving history."""
    history = record.get("status_history")
    base = record.get("status", "accepted")
    if isinstance(history, list) and history:
        entries = []
        for entry in history:
            if not isinstance(entry, dict):
                continue
            ts = _ts(entry.get("at") or entry.get("changed_at") or entry.get("recorded_at"))
            if ts is not None:
                entries.append((ts, entry.get("status", base)))
        entries.sort(key=lambda x: x[0])
        if at is None:
            return entries[-1][1] if entries else base
        effective = None
        for ts, st in entries:
            if ts <= at:
                effective = st
            else:
                break
        # Before the first recorded history event the status is unknown unless
        # the caller explicitly provided an earlier state.
        return effective if effective is not None else "unknown"
    if base == "superseded":
        # A record marked superseded without a history/superseded_at cannot
        # prove it was superseded at an earlier knowledge time.
        sup_at = _ts(record.get("superseded_at"))
        if sup_at is not None:
            if at is None:
                return "superseded"
            return "superseded" if at >= sup_at else "accepted"
        return "superseded"
    if base == "retracted" and record.get("retracted_at"):
        r_at = _ts(record.get("retracted_at"))
        if r_at is not None and at is not None and at < r_at:
            # Was accepted before the retraction if history/acceptance is
            # otherwise established.
            return "accepted"
    return base


def _effective_status_at(record: dict, knowledge_at: datetime | None, all_records: list[dict]) -> str:
    st = _status_history_at(record, knowledge_at)
    if st in {"accepted", "active"}:
        rid = record.get("id")
        if knowledge_at is not None and rid:
            for other in all_records:
                if other is record:
                    continue
                ots = _recorded_ts(other)
                if ots is None or ots > knowledge_at:
                    continue
                sup = other.get("supersedes")
                if sup == rid or (isinstance(sup, list) and rid in sup):
                    ost = _status_history_at(other, knowledge_at)
                    if ost in {"accepted", "active"}:
                        return "superseded"
        return st
    return st


def _current_status(record: dict, all_records: list[dict]) -> str:
    """Editorial status in the current data set (history-aware)."""
    base = record.get("status", "accepted")
    hist = record.get("status_history")
    if isinstance(hist, list) and hist:
        entries = [e for e in hist if isinstance(e, dict) and e.get("status")]
        if entries:
            entries.sort(key=lambda e: str(e.get("at") or e.get("changed_at") or ""))
            base = entries[-1]["status"]
    if base in {"accepted", "active"}:
        rid = record.get("id")
        if rid:
            for other in all_records:
                if other is record:
                    continue
                sup = other.get("supersedes")
                if sup == rid or (isinstance(sup, list) and rid in sup):
                    ost = other.get("status", "accepted")
                    if ost in {"accepted", "active", "published"}:
                        return "superseded"
    return base


def value_at(assertions: list[dict], as_of: str, known_at: str | None = None) -> dict:
    """What value was in force on a validity date?

    With ``known_at`` supplied, this is the combined bitemporal question: what
    was in force on ``as_of`` according to knowledge available at ``known_at``?
    Without it, the current accepted view is used (superseded/retracted current
    statuses are excluded).  Missing knowledge/receipt times never fall back to
    observation or creation times.
    """
    d = _d(as_of)
    if d is None:
        return {"status": "unknown", "value": None, "reason": "invalid_valid_at"}
    if known_at is not None:
        kts = _ts(known_at)
        if kts is None:
            return {"status": "unknown", "value": None, "reason": "invalid_known_at"}
        return bitemporal_value_at(assertions, as_of, known_at)
    applicable = []
    unknown_period = []
    for a in assertions:
        status = _current_status(a, assertions)
        if status in CURRENT_INACTIVE or status in UNKNOWN_STATES:
            continue
        w = _covers(a, d)
        if w is True:
            applicable.append(a)
        elif w is None:
            unknown_period.append(a)
    if not applicable:
        if unknown_period:
            return {
                "status": "unknown",
                "value": None,
                "candidates": [x.get("value") for x in unknown_period],
                "reason": "valid_period_unknown",
            }
        return {"status": "unknown", "value": None, "candidates": [], "reason": "no_valid_assertion"}
    distinct = {_value_key(a.get("value")) for a in applicable}
    if len(distinct) > 1:
        return {
            "status": "contradictory",
            "value": None,
            "candidates": [a.get("value") for a in applicable],
            "assertions": sorted(str(a.get("id")) for a in applicable),
        }
    accepted = [a for a in applicable if _current_status(a, assertions) == "accepted"]
    if not accepted:
        return {
            "status": "unverified",
            "value": applicable[0].get("value"),
            "candidates": [a.get("value") for a in applicable],
        }
    return {
        "status": "known",
        "value": accepted[0].get("value"),
        "assertions": sorted(str(a.get("id")) for a in accepted),
    }


def bitemporal_value_at(assertions: list[dict], valid_at: str, known_at: str) -> dict:
    """Combined bitemporal query: value at valid_at as known at known_at."""
    vd = _d(valid_at)
    kts = _ts(known_at)
    if vd is None or kts is None:
        return {"status": "unknown", "value": None, "reason": "invalid_temporal_argument"}
    known_records: list[dict] = []
    knowledge_unknown: list[str] = []
    for a in assertions:
        rts = _recorded_ts(a)
        if rts is None:
            # No receipt/registration time: cannot establish that Andromeda
            # knew it at known_at.  Observation time is not a substitute.
            if _status_history_at(a, None) not in CURRENT_INACTIVE:
                knowledge_unknown.append(str(a.get("id")))
            continue
        if rts <= kts:
            known_records.append(a)
    applicable = []
    period_unknown = []
    for a in known_records:
        eff = _effective_status_at(a, kts, known_records)
        if eff not in {"accepted", "active"}:
            continue
        w = _covers(a, vd)
        if w is True:
            applicable.append(a)
        elif w is None:
            period_unknown.append(a)
    if not applicable:
        if period_unknown:
            return {
                "status": "unknown",
                "value": None,
                "candidates": [x.get("value") for x in period_unknown],
                "reason": "valid_period_unknown",
                "knowledge_unknown_ids": sorted(knowledge_unknown),
            }
        return {
            "status": "unknown",
            "value": None,
            "candidates": [],
            "reason": "no_known_valid_assertion",
            "knowledge_unknown_ids": sorted(knowledge_unknown),
        }
    distinct = {_value_key(a.get("value")) for a in applicable}
    if len(distinct) > 1:
        return {
            "status": "contradictory",
            "value": None,
            "candidates": [a.get("value") for a in applicable],
            "assertions": sorted(str(a.get("id")) for a in applicable),
            "knowledge_unknown_ids": sorted(knowledge_unknown),
        }
    winner = sorted(applicable, key=lambda a: (_recorded_ts(a) or datetime.min.replace(tzinfo=timezone.utc), str(a.get("version", ""))))[-1]
    return {
        "status": "known",
        "value": winner.get("value"),
        "assertions": sorted(str(a.get("id")) for a in applicable),
        "knowledge_unknown_ids": sorted(knowledge_unknown),
    }


def known_at(records: list[dict], as_of: str, known_field: str = "recorded_at") -> list[dict]:
    """Records known to Andromeda at a timestamp.

    Only the explicit registration/knowledge timestamp counts.  There is no
    fallback to ``observed_at`` or ``created_at``; a record with unknown
    receipt time is not asserted as known.
    """
    ts = _ts(as_of)
    if ts is None:
        return []
    out = []
    for r in records:
        if known_field not in r:
            continue
        rts = _ts(r.get(known_field))
        if rts is not None and rts <= ts:
            out.append(r)
    return out


def published_at(publications: list[dict], as_of: str) -> list[dict]:
    """Records currently published at an exact timestamp (retractions inclusive)."""
    ts = _ts(as_of)
    if ts is None:
        return []
    out = []
    for p in publications:
        if "published_at" not in p:
            continue
        pubs = p.get("published_at")
        pub_ts = _ts(pubs)
        if pub_ts is None or pub_ts > ts:
            continue
        # Retraction time is an event timestamp; if retracted status is present
        # without a timestamp, it is not possible to claim active publication.
        if "retracted_at" in p:
            ret_ts = _ts(p.get("retracted_at"))
            if ret_ts is not None and ret_ts <= ts:
                continue
            if ret_ts is None and p.get("retracted_at") is not None:
                continue
        if p.get("status") == "retracted" and "retracted_at" not in p:
            continue
        out.append(p)
    return out


def history(records: list[dict], sort_field: str = "recorded_at") -> list[dict]:
    """Versions in deterministic order (never rewritten)."""
    return sorted(records, key=lambda r: (str(r.get(sort_field) or ""), str(r.get("id", ""))))


def retro_correct(records: list[dict], correction: dict) -> list[dict]:
    """Append a correction version without mutating prior records/statuses."""
    new = copy.deepcopy(correction)
    if not new.get("recorded_at"):
        raise ValueError("CORRECTION_REQUIRES_RECORDED_AT")
    existing_versions = [r.get("version") for r in records if isinstance(r.get("version"), int)]
    new.setdefault("version", (max(existing_versions) + 1) if existing_versions else 1)
    if "supersedes" not in new and records:
        # Default supersession target: most recent accepted/active version of
        # the same subject/predicate when provided, otherwise the last record.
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


def dedupe_observations(records: list[dict]) -> list[dict]:
    """Deduplicate only fully identified identical observations.

    Technical keys include publisher/source, artifact, document edition,
    fragment/locator, dataset, extraction method+version, observed timestamp,
    and extracted value digest.  Conflicting extracted values are never dropped
    merely because the technical locator collides.
    """
    seen: set[str] = set()
    out: list[dict] = []
    for r in records:
        key_payload = {
            "source": r.get("source_ref") or r.get("publisher_ref") or r.get("source"),
            "artifact": r.get("artifact_ref") or r.get("artifact"),
            "edition": r.get("edition_ref") or r.get("document_edition") or r.get("edition"),
            "fragment": r.get("fragment_ref") or r.get("fragment") or r.get("locator"),
            "dataset": r.get("dataset_name") or r.get("dataset"),
            "method": r.get("method") or r.get("extraction_method"),
            "method_version": r.get("method_version") or r.get("extractor_version"),
            "observed_at": r.get("observed_at"),
            "value": r.get("value_digest") or r.get("raw_value") or r.get("extracted_value"),
        }
        # An incomplete locator/method/value means identity cannot be
        # established; never silently collapse it.
        if any(v in (None, "") for v in key_payload.values()):
            out.append(r)
            continue
        key = json.dumps(key_payload, sort_keys=True, ensure_ascii=False, default=str)
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def candidate_match(
    target_id: str,
    candidate_ref: str,
    method: str,
    evidence: list | None = None,
    decision: str | None = None,
) -> dict:
    """Name/code/model similarity yields only a candidate unless evidenced and decided."""
    evidence = evidence or []
    if decision and evidence:
        return {
            "target_ref": target_id,
            "candidate_ref": candidate_ref,
            "match_status": "confirmed",
            "method": method,
            "evidence_refs": evidence,
            "decision_ref": decision,
        }
    return {
        "target_ref": target_id,
        "candidate_ref": candidate_ref,
        "match_status": "proposed",
        "method": method,
        "evidence_refs": evidence,
        "decision_ref": None,
        "auto_merged": False,
    }


def _entity_type(obj: dict) -> str | None:
    for k in ("entity_type", "type", "kind"):
        if obj.get(k) is not None:
            return str(obj.get(k))
    return None


def _require_decision(change: dict) -> str:
    if not change.get("decision_ref"):
        raise ValueError("IDENTITY_CHANGE_REQUIRES_DECISION")
    return str(change["decision_ref"])


def _clone_state(entities: dict) -> dict:
    state = copy.deepcopy(entities)
    state.setdefault("_history", [])
    if "_relationships" in state and not isinstance(state["_relationships"], list):
        raise ValueError("RELATIONSHIPS_MUST_BE_LIST")
    return state


def _absorbed_snapshot(state: dict, ids: list[str]) -> dict:
    return {k: copy.deepcopy(state.get(k)) for k in ids if k in state}


def apply_identity_change(entities: dict, change: dict) -> dict:
    """Apply merge/split/unmerge/rename/recode/transfer with full history.

    * merge: all referenced sources/target must exist; no self merge, no merge
      of different entity types, no merging an already merged entity (use
      unmerge first), no cycles.  History stores pre-change snapshots.
    * unmerge: restores the absorbed entity's pre-merge snapshot while keeping
      any edits made to the surviving target after the merge.  Repeating an
      unmerge fails rather than silently succeeding.
    * split: marks source split and creates distinct target objects (new IDs
      must not already exist); reversible only by explicit new identity decision.
    """
    state = _clone_state(entities)
    history_list = state["_history"]
    decision = _require_decision(change)
    change_id = change.get("change_id") or f"{decision}:{len(history_list) + 1}"
    if any(isinstance(h, dict) and h.get("change_id") == change_id for h in history_list):
        raise ValueError("DUPLICATE_IDENTITY_CHANGE")
    kind = change.get("change_kind")
    rels = state.get("_relationships", [])
    if not isinstance(rels, list):
        raise ValueError("RELATIONSHIPS_MUST_BE_LIST")

    if kind == "merge":
        sources = list(change.get("source_refs", []))
        targets = list(change.get("target_refs", []))
        if not sources or len(targets) != 1:
            raise ValueError("MERGE_REQUIRES_SOURCES_AND_ONE_TARGET")
        if len(set(sources)) != len(sources):
            raise ValueError("MERGE_DUPLICATE_SOURCE_ID")
        target = targets[0]
        if not target or target not in state:
            raise ValueError("MERGE_TARGET_MISSING")
        if any(s not in state for s in sources):
            raise ValueError("MERGE_SOURCE_MISSING")
        if target in state and not isinstance(state[target], dict):
            raise ValueError("MERGE_TARGET_INVALID")
        participants = sorted(set(sources) | {target})
        if len(participants) < 2:
            raise ValueError("MERGE_SELF_REQUIRES_DISTINCT_OBJECTS")
        # If target is also listed among sources, it is the surviving object
        # and is not marked merged; otherwise all sources are absorbed.
        absorbed = [s for s in sources if s != target]
        if not absorbed:
            raise ValueError("MERGE_NO_ABSORBED_OBJECT")
        for pid in participants:
            obj = state[pid]
            if not isinstance(obj, dict):
                raise ValueError("MERGE_PARTICIPANT_INVALID")
            if obj.get("status") == "merged":
                raise ValueError("MERGE_ALREADY_MERGED")
            if obj.get("status") == "split":
                raise ValueError("MERGE_SPLIT_OBJECT_REQUIRES_DECISION")
        types = {_entity_type(state[pid]) for pid in participants}
        if len(types) > 1 or (None in types and any(t is not None for t in types)):
            raise ValueError("MERGE_TYPE_MISMATCH")
        # No identity cycles: none of the participants may already point at a
        # participant as merged_into, and active survivors must not form loops.
        for pid in participants:
            seen = set()
            cur = state[pid].get("merged_into")
            while cur:
                if cur in seen or cur in participants:
                    raise ValueError("MERGE_CYCLE")
                seen.add(cur)
                nxt = state.get(cur, {})
                cur = nxt.get("merged_into") if isinstance(nxt, dict) else None
        before_absorbed = _absorbed_snapshot(state, absorbed)
        target_before = copy.deepcopy(state[target])
        for s in absorbed:
            state[s]["status"] = "merged"
            state[s]["merged_into"] = target
            state[s]["merge_ref"] = change_id
        history_list.append({
            "change_id": change_id,
            "decision_ref": decision,
            "change": copy.deepcopy(change),
            "before_absorbed": before_absorbed,
            "target_before": target_before,
            "relationships_before": copy.deepcopy(rels),
            "active": True,
        })
        return state

    if kind == "unmerge":
        sources = list(change.get("source_refs", []))
        targets = list(change.get("target_refs", []))
        if not sources:
            raise ValueError("UNMERGE_REQUIRES_SOURCES")
        target = targets[0] if targets else None
        if not target or target not in state:
            raise ValueError("UNMERGE_TARGET_MISSING")
        for s in sources:
            if s not in state:
                raise ValueError("UNMERGE_SOURCE_MISSING")
            if s == target:
                raise ValueError("UNMERGE_SOURCE_EQUALS_TARGET")
            obj = state[s]
            if obj.get("status") != "merged" or obj.get("merged_into") != target:
                raise ValueError("UNMERGE_SOURCE_NOT_MERGED_INTO_TARGET")
        # Find latest active merge record covering all requested sources.
        match = None
        for h in reversed(history_list):
            if h.get("active") and h.get("change", {}).get("change_kind") == "merge":
                ch = h.get("change", {})
                tgt_list = ch.get("target_refs") or []
                absorbed = [x for x in ch.get("source_refs", []) if x != (tgt_list[0] if tgt_list else None)]
                if tgt_list and tgt_list[0] == target and all(s in absorbed for s in sources):
                    match = h
                    break
        if not match:
            raise ValueError("UNMERGE_NO_MATCHING_MERGE")
        # Restore only the pre-merge snapshots of the absorbed objects.  The
        # surviving target keeps edits made after merge (do not overwrite with
        # target_before).  Restore relationships snapshot entries whose
        # endpoints are absent, preserving newly created links.
        for s in sources:
            snap = match.get("before_absorbed", {}).get(s)
            if snap is None:
                raise ValueError("UNMERGE_SNAPSHOT_MISSING")
            state[s] = copy.deepcopy(snap)
        # Relationships: merge did not delete links in this reference state;
        # keep current links and re-add any historical link absent after merge.
        current_ids = {r.get("id") for r in rels if isinstance(r, dict) and r.get("id")}
        for r in match.get("relationships_before", []):
            if isinstance(r, dict) and r.get("id") and r["id"] not in current_ids:
                rels.append(copy.deepcopy(r))
        match["active"] = False
        match["unmerged_by"] = change_id
        history_list.append({
            "change_id": change_id,
            "decision_ref": decision,
            "change": copy.deepcopy(change),
            "restored": sources,
            "unmerged_merge_id": match.get("change_id"),
        })
        return state

    if kind == "split":
        sources = list(change.get("source_refs", []))
        targets = list(change.get("target_refs", []))
        if len(sources) != 1:
            raise ValueError("SPLIT_REQUIRES_ONE_SOURCE")
        src = sources[0]
        if src not in state:
            raise ValueError("SPLIT_SOURCE_MISSING")
        if len(targets) < 2 or len(set(targets)) != len(targets):
            raise ValueError("SPLIT_REQUIRES_TWO_DISTINCT_TARGETS")
        if src in targets:
            raise ValueError("SPLIT_TARGET_CANNOT_BE_SOURCE")
        if state[src].get("status") == "split":
            raise ValueError("SPLIT_SOURCE_ALREADY_SPLIT")
        if state[src].get("status") == "merged":
            raise ValueError("SPLIT_MERGED_SOURCE_REQUIRES_UNMERGE_FIRST")
        for t in targets:
            if not t or t in state:
                raise ValueError("SPLIT_TARGET_ALREADY_EXISTS")
        before = copy.deepcopy(state[src])
        state[src]["status"] = "split"
        state[src]["split_into"] = targets
        state[src]["split_ref"] = change_id
        for t in targets:
            new_obj = copy.deepcopy(before)
            new_obj["id"] = t
            new_obj["status"] = "active"
            new_obj["split_from"] = src
            new_obj["split_ref"] = change_id
            state[t] = new_obj
        history_list.append({
            "change_id": change_id,
            "decision_ref": decision,
            "change": copy.deepcopy(change),
            "before_source": before,
            "created_targets": targets,
            "change_kind": "split",
            "active": True,
        })
        return state

    if kind in {"rename", "recode", "transfer"}:
        sources = list(change.get("source_refs", []))
        if not sources:
            raise ValueError(f"{kind.upper()}_REQUIRES_SOURCE")
        for s in sources:
            if s not in state:
                raise ValueError(f"{kind.upper()}_SOURCE_MISSING")
            if state[s].get("status") == "merged":
                raise ValueError(f"{kind.upper()}_MERGED_SOURCE_REQUIRES_REVIEW")
        before = copy.deepcopy({s: state.get(s) for s in sources})
        for sid in sources:
            obj = state[sid]
            if kind == "rename":
                if change.get("new_name") is None:
                    raise ValueError("RENAME_REQUIRES_NEW_NAME")
                obj.setdefault("previous_names", []).append(obj.get("name"))
                obj["name"] = change["new_name"]
            elif kind == "recode":
                if change.get("new_code") is None:
                    raise ValueError("RECODE_REQUIRES_NEW_CODE")
                obj.setdefault("previous_codes", []).append(obj.get("code"))
                obj["code"] = change["new_code"]
            elif kind == "transfer":
                if change.get("new_owner_ref") is None:
                    raise ValueError("TRANSFER_REQUIRES_NEW_OWNER")
                obj.setdefault("previous_owner_refs", []).append(obj.get("owner_ref"))
                obj["owner_ref"] = change["new_owner_ref"]
        history_list.append({
            "change_id": change_id,
            "decision_ref": decision,
            "change": copy.deepcopy(change),
            "before": before,
        })
        return state

    raise ValueError(f"UNKNOWN_IDENTITY_CHANGE:{kind}")
