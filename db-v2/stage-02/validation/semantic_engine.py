# -*- coding: utf-8 -*-
"""Executable semantic validator for Stage 02 model instances.

Instances are deliberately technology-neutral JSON documents:

{
  "context": {"release_id": "...", "known_at": "2026-12-15"},
  "entities": [{"entity_id": "ORG-001", "instance_id": "org:bmstu",
                "properties": {...}, "status": "active",
                "valid_from": "2020-01-01", "valid_to": null,
                "observed_at": "...", "recorded_at": "...",
                "published_at": "...", "release_id": "..."}],
  "relationships": [{"relationship_id": "REL-001", "source_id": "...",
                     "target_id": "...", "valid_from": "...", "valid_to": "..."}]
}

The engine is a reference validator, not a backend.  It reports machine-readable
error codes suitable for negative tests.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from typing import Any

from place_aggregation import aggregate_places, AllocationInputError
from requirement_engine import validate_tree, RuleTreeError

AGGREGATION_RULE_VERSION = "seat-aggregation-v2"

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
MODEL_PATH = os.path.join(STAGE, "domain-model.json")

UNKNOWN_STATES = {"unknown", "not_stated", "not_applicable", "contradictory", "unverified", "extraction_failed", "withheld"}
STATUS_ATTRS = {"status", "review_status", "match_status", "aggregation_status", "storage_status", "availability_status", "extraction_status", "claim_status"}
HEX64 = re.compile(r"^[0-9a-f]{64}$")


class SemanticError(ValueError):
    def __init__(self, code: str, message: str, path: str = ""):
        self.code = code
        self.message = message
        self.path = path
        super().__init__(f"{code}: {message}")


class Model:
    def __init__(self, model: dict | None = None, path: str = MODEL_PATH):
        if model is None:
            with open(path, encoding="utf-8") as f:
                model = json.load(f)
        self.data = model
        self.entities = {e["entity_id"]: e for e in model["entities"]}
        self.attrs = {a["attribute_id"]: a for a in model["attributes"]}
        self.rels = {r["relationship_id"]: r for r in model["relationships"]}
        self.invs = {i["rule_id"]: i for i in model["invariants"]}
        self.lifecycles = {l["lifecycle_id"]: l for l in model["lifecycles"]}
        self.types = {t["type_id"] for t in model["conceptual_types"]}
        self.by_entity_attrs = defaultdict(dict)
        for a in model["attributes"]:
            self.by_entity_attrs[a["entity_id"]][a["semantic_name"]] = a

    def entity_attr(self, entity_id: str, name: str) -> dict | None:
        return self.by_entity_attrs.get(entity_id, {}).get(name)


def _issue(code: str, message: str, path: str = "") -> dict:
    return {"code": code, "message": message, "path": path}


def _parse_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _parse_dt(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        s = str(value).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("datetime must be timezone-aware")
    return dt


def _check_interval(obj: Any, path: str) -> list[dict]:
    if not isinstance(obj, dict):
        return [_issue("INVALID_INTERVAL", "date interval must be an object", path)]
    if obj.get("unknown") is True:
        return []
    try:
        start = _parse_date(obj.get("start") if "start" in obj else obj.get("valid_from"))
        end = _parse_date(obj.get("end") if "end" in obj else obj.get("valid_to"))
    except Exception as e:
        return [_issue("INVALID_DATE", f"bad interval date: {e}", path)]
    if start and end and start > end:
        return [_issue("INVALID_INTERVAL", f"interval start {start} > end {end}", path)]
    if start is None and end is None and not obj.get("open_start") and not obj.get("open_end"):
        return [_issue("INVALID_INTERVAL", "interval has no bounds and is not marked unknown/open", path)]
    end_explicit_open = obj.get("open_end") is True or ("end" in obj and obj.get("end") is None) or ("valid_to" in obj and obj.get("valid_to") is None)
    start_explicit_open = obj.get("open_start") is True or ("start" in obj and obj.get("start") is None) or ("valid_from" in obj and obj.get("valid_from") is None)
    if start is not None and end is None and not end_explicit_open:
        return [_issue("INVALID_INTERVAL", "one-sided interval requires explicit open_end", path)]
    if end is not None and start is None and not start_explicit_open:
        return [_issue("INVALID_INTERVAL", "one-sided interval requires explicit open_start", path)]
    return []


def _check_value(attr: dict, value: Any, instance_ids: dict[str, dict], path: str) -> list[dict]:
    issues = []
    ctype = attr["conceptual_type"]
    name = attr["semantic_name"]
    # epistemic wrapper
    if isinstance(value, dict) and "status" in value and name not in STATUS_ATTRS:
        status = value.get("status")
        if status == "known":
            if "value" not in value:
                return [_issue("UNKNOWN_WITHOUT_VALUE", f"{name}: known requires value", path)]
            return _check_plain(attr, value["value"], instance_ids, path)
        if status not in UNKNOWN_STATES:
            return [_issue("INVALID_EPISTEMIC_STATUS", f"{name}: unknown status {status}", path)]
        raw = attr.get("unknown_semantics", "")
        tokens = {x.strip() for x in str(raw).replace(",", ";").split(";") if x.strip()}
        if raw == "unknown_not_recorded":
            tokens.update({"unknown", "not_recorded"})
        if status == "contradictory":
            if not value.get("candidates"):
                return [_issue("CONTRADICTION_WITHOUT_CANDIDATES", f"{name}: contradictory requires candidates", path)]
            return []
        if status not in tokens:
            return [_issue("UNKNOWN_STATUS_NOT_ALLOWED", f"{name}: status {status} not declared in unknown_semantics", path)]
        return []
    return _check_plain(attr, value, instance_ids, path)


def _check_plain(attr: dict, value: Any, instance_ids: dict[str, dict], path: str) -> list[dict]:
    ctype = attr["conceptual_type"]
    name = attr["semantic_name"]
    allowed = [x.strip() for x in str(attr.get("allowed_values", "")).split(";") if x.strip()]
    ref_entities = [x for x in allowed if x in {"ORG-001", "ORG-002", "ORG-003", "ORG-004", "ORG-005", "ORG-006", "ORG-007", "ORG-008", "ORG-009", "PRG-001", "PRG-002", "PRG-003", "PRG-004", "PRG-005", "PRG-006", "PRG-007", "ADM-001", "ADM-002", "ADM-003", "ADM-004", "ADM-005", "ADM-006", "ADM-007", "ADM-008", "ADM-009", "ADM-010", "ADM-011", "ADM-012", "ADM-013", "ADM-014", "ADM-015", "ADM-016", "ADM-017", "ADM-018", "ADM-019", "CUR-001", "CUR-002", "CUR-003", "CUR-004", "CUR-005", "CUR-006", "CUR-007", "CUR-008", "CUR-009", "CUR-010", "CUR-011", "CLS-001", "CLS-002", "CLS-003", "CLS-004", "CLS-005", "PRV-001", "PRV-002", "PRV-003", "PRV-004", "PRV-005", "PRV-006", "PRV-007", "PRV-008", "PRV-009", "PRV-010", "PRV-011", "PRV-012", "IDN-001", "IDN-002", "CAR-001", "CAR-002", "CAR-003", "CAR-004", "CAR-005", "CAR-006", "CAR-007", "CAR-008", "CAR-009", "CAR-010", "CAR-011", "GOV-001", "GOV-002", "GOV-003", "GOV-004", "GOV-005", "GOV-006", "GOV-007", "GOV-008", "GOV-009", "GOV-010", "PUB-001", "PUB-002", "PUB-003", "EXT-001", "EXT-002", "EXT-003", "EVT-001"}]
    if ctype == "reference":
        card = str(attr.get("cardinality", "1"))
        is_list_c = card in {"0..*", "1..*", "2..*"}
        if is_list_c:
            if not isinstance(value, list):
                return [_issue("REFERENCE_CARDINALITY", f"{name}: expected a list ({card})", path)]
            values = value
            min_count = 0 if card.startswith("0") else (2 if card.startswith("2") else 1)
            max_count = None
            if len(values) < min_count:
                return [_issue("REFERENCE_CARDINALITY", f"{name}: expected at least {min_count} references", path)]
        else:
            if isinstance(value, list):
                return [_issue("REFERENCE_CARDINALITY", f"{name}: expected a single reference ({card})", path)]
            values = [value]
        if not values and card != "0..*":
            return [_issue("INVALID_REFERENCE", f"{name}: empty reference", path)]
        for v in values:
            if not isinstance(v, str) or v not in instance_ids:
                return [_issue("MISSING_REFERENCE", f"{name}: reference {v!r} does not resolve", path)]
            if ref_entities and instance_ids[v]["entity_id"] not in ref_entities:
                return [_issue("REFERENCE_TYPE_MISMATCH", f"{name}: {v} is {instance_ids[v]['entity_id']}, expected {ref_entities}", path)]
        return []
    if ctype == "money":
        if not isinstance(value, dict) or "amount" not in value or not value.get("currency"):
            return [_issue("INVALID_MONEY", f"{name}: money requires amount and currency", path)]
        if isinstance(value["amount"], bool) or not isinstance(value["amount"], (int, float)):
            return [_issue("INVALID_MONEY", f"{name}: amount must be numeric", path)]
        return []
    if ctype == "date_interval":
        return _check_interval(value, path)
    if ctype == "workload":
        if not isinstance(value, dict):
            return [_issue("INVALID_WORKLOAD", f"{name}: workload must be an object", path)]
        for k, v in value.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                return [_issue("INVALID_WORKLOAD", f"{name}.{k}: workload values must be numeric", path)]
            if v < 0:
                return [_issue("INVALID_WORKLOAD", f"{name}.{k}: workload cannot be negative", path)]
        return []
    if ctype == "expression":
        if not isinstance(value, (dict, list, str)):
            return [_issue("INVALID_EXPRESSION", f"{name}: expression must be structured", path)]
        return []
    if ctype == "typed_value":
        if isinstance(value, bool) or isinstance(value, (str, int, float, dict, list)):
            return []
        return [_issue("INVALID_TYPED_VALUE", f"{name}: unsupported typed value {type(value).__name__}", path)]
    if ctype == "datetime":
        try:
            _parse_dt(value)
        except Exception as e:
            return [_issue("INVALID_DATETIME", f"{name}: {e}", path)]
        return []
    if ctype == "date":
        try:
            _parse_date(value)
        except Exception as e:
            return [_issue("INVALID_DATE", f"{name}: {e}", path)]
        return []
    if ctype == "boolean":
        if not isinstance(value, bool):
            return [_issue("INVALID_BOOLEAN", f"{name}: expected boolean, got {type(value).__name__}", path)]
        return []
    if ctype in {"integer", "duration_months"}:
        if isinstance(value, bool) or not isinstance(value, int):
            return [_issue("INVALID_INTEGER", f"{name}: expected integer", path)]
        if value < 0 and attr.get("semantic_name") not in {"signed_value"}:
            return [_issue("INVALID_INTEGER", f"{name}: negative value not allowed by generic count semantics", path)]
        return []
    if ctype in {"decimal", "score"}:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return [_issue("INVALID_NUMBER", f"{name}: expected number", path)]
        return []
    if ctype == "percentage":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not (0 <= value <= 1):
            return [_issue("INVALID_PERCENTAGE", f"{name}: expected 0..1", path)]
        return []
    if ctype == "digest":
        if not isinstance(value, str) or not HEX64.match(value):
            return [_issue("INVALID_DIGEST", f"{name}: expected lowercase sha256", path)]
        return []
    if ctype == "enum" and str(attr.get("cardinality", "1")) in {"0..*", "1..*", "2..*"}:
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            return [_issue("INVALID_ENUM_LIST", f"{name}: expected list of enum strings", path)]
        bad = [x for x in value if allowed and x not in allowed]
        return [_issue("INVALID_ENUM", f"{name}: {bad} not in {allowed}", path)] if bad else []
    if ctype in {"text_list"} or (str(attr.get("cardinality", "1")) in {"0..*", "1..*", "2..*"} and ctype in {"code", "text", "reference"}):
        if ctype == "reference":
            return _check_plain({**attr, "cardinality": "1"}, value, instance_ids, path) if isinstance(value, list) and len(value) == 1 else _check_plain({**attr, "conceptual_type": "reference"}, value, instance_ids, path)
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            return [_issue("INVALID_LIST", f"{name}: expected string list", path)]
        return []
    if ctype in {"object", "unknown"}:
        if not isinstance(value, dict):
            return [_issue("INVALID_OBJECT", f"{name}: expected object", path)]
        return []
    # text/code/enum/version_label/identifier/any other scalar
    if ctype == "enum":
        if not isinstance(value, str) or (allowed and value not in allowed):
            return [_issue("INVALID_ENUM", f"{name}: {value!r} not in {allowed}", path)]
        return []
    if not isinstance(value, str):
        return [_issue("INVALID_TEXT", f"{name}: expected string", path)]
    if value == "":
        return [_issue("EMPTY_VALUE", f"{name}: empty string is not a known value", path)]
    if allowed and ctype == "code" and value not in allowed:
        return [_issue("INVALID_CODE", f"{name}: {value!r} not in allowed values", path)]
    return []


def _check_entity_temporal(e: dict, context: dict) -> list[dict]:
    issues = []
    try:
        vf, vt = _parse_date(e.get("valid_from")), _parse_date(e.get("valid_to"))
        if vf and vt and vf > vt:
            issues.append(_issue("INVALID_INTERVAL", "entity valid_from > valid_to", e.get("instance_id", "")))
        observed = _parse_dt(e.get("observed_at"))
        recorded = _parse_dt(e.get("recorded_at"))
        decided = _parse_dt(e.get("decided_at"))
        published = _parse_dt(e.get("published_at"))
        if observed and recorded and recorded < observed:
            issues.append(_issue("TEMPORAL_ORDER", "recorded_at < observed_at", e.get("instance_id", "")))
        if observed and decided and decided < observed:
            issues.append(_issue("TEMPORAL_ORDER", "decided_at < observed_at", e.get("instance_id", "")))
        if decided and published and published < decided:
            issues.append(_issue("TEMPORAL_ORDER", "published_at < decided_at", e.get("instance_id", "")))
        known_at = context.get("known_at")
        if known_at and recorded:
            if _parse_dt(known_at) and recorded > _parse_dt(known_at):
                issues.append(_issue("KNOWLEDGE_AFTER_CONTEXT", "recorded_at is after context.known_at", e.get("instance_id", "")))
    except Exception as ex:
        issues.append(_issue("INVALID_DATETIME", str(ex), e.get("instance_id", "")))
    return issues


def validate_instance(instance: dict, model: Model | None = None) -> list[dict]:
    model = model or Model()
    issues: list[dict] = []
    entities = instance.get("entities", [])
    relationships = instance.get("relationships", [])
    context = instance.get("context", {})
    if not isinstance(entities, list):
        return [_issue("INVALID_INSTANCE", "entities must be a list", "entities")]
    instance_ids: dict[str, dict] = {}
    for i, e in enumerate(entities):
        path = f"entities[{i}]"
        eid = e.get("instance_id")
        et = e.get("entity_id")
        if not eid:
            issues.append(_issue("MISSING_INSTANCE_ID", "entity has no instance_id", path))
            continue
        if eid in instance_ids:
            issues.append(_issue("DUPLICATE_INSTANCE", f"duplicate instance_id {eid}", path))
        instance_ids[eid] = e
        if et not in model.entities:
            issues.append(_issue("UNKNOWN_ENTITY", f"unknown entity_id {et}", path))
            continue
        entity_def = model.entities[et]
        props = e.get("properties", {})
        if not isinstance(props, dict):
            issues.append(_issue("INVALID_PROPERTIES", "properties must be an object", path))
            continue
        # unknown properties
        known_names = model.by_entity_attrs.get(et, {})
        for pname in props:
            if pname not in known_names:
                issues.append(_issue("UNKNOWN_PROPERTY", f"{et} has no property {pname}", path))
        # mandatory
        for aid in entity_def["mandatory_properties"]:
            attr = model.attrs[aid]
            if attr["semantic_name"] not in props:
                issues.append(_issue("MISSING_MANDATORY_PROPERTY", f"{et}.{attr['semantic_name']} is mandatory", path))
        # values
        for pname, value in props.items():
            attr = known_names.get(pname)
            if attr and attr["conceptual_type"] != "reference":
                issues.extend(_check_value(attr, value, instance_ids, f"{path}.{pname}"))
        # lifecycle state attributes
        lc = model.lifecycles.get(entity_def["lifecycle"])
        if lc:
            for pname in STATUS_ATTRS:
                if pname in props and isinstance(props[pname], str):
                    if props[pname] not in lc["states"]:
                        issues.append(_issue("INVALID_LIFECYCLE_STATE", f"{et}.{pname}={props[pname]} not in {lc['states']}", path))
        issues.extend(_check_entity_temporal(e, context))

    # reference validation needs all instance ids; repeat only reference attrs
    for e in entities:
        et = e.get("entity_id")
        if et not in model.entities:
            continue
        for pname, value in (e.get("properties") or {}).items():
            attr = model.by_entity_attrs.get(et, {}).get(pname)
            if attr and attr["conceptual_type"] == "reference":
                issues.extend(_check_value(attr, value, instance_ids, f"{e.get('instance_id')}.{pname}"))

    # relationships
    rel_counts_source = defaultdict(lambda: defaultdict(int))
    rel_counts_target = defaultdict(lambda: defaultdict(int))
    seen_rel = set()
    for i, r in enumerate(relationships):
        path = f"relationships[{i}]"
        rid = r.get("relationship_id")
        if rid not in model.rels:
            issues.append(_issue("UNKNOWN_RELATIONSHIP", f"unknown relationship_id {rid}", path))
            continue
        rel = model.rels[rid]
        sid, tid = r.get("source_id"), r.get("target_id")
        if sid not in instance_ids or tid not in instance_ids:
            issues.append(_issue("MISSING_RELATIONSHIP_ENDPOINT", f"{rid}: missing source/target instance", path))
            continue
        if instance_ids[sid]["entity_id"] != rel["source_entity"]:
            issues.append(_issue("RELATIONSHIP_SOURCE_TYPE", f"{rid}: source {sid} is {instance_ids[sid]['entity_id']}, expected {rel['source_entity']}", path))
        if instance_ids[tid]["entity_id"] != rel["target_entity"]:
            issues.append(_issue("RELATIONSHIP_TARGET_TYPE", f"{rid}: target {tid} is {instance_ids[tid]['entity_id']}, expected {rel['target_entity']}", path))
        key = (rid, sid, tid)
        if key in seen_rel:
            issues.append(_issue("DUPLICATE_RELATIONSHIP", f"{rid} {sid}->{tid}", path))
        seen_rel.add(key)
        rel_counts_source[rid][sid] += 1
        rel_counts_target[rid][tid] += 1
        try:
            vf, vt = _parse_date(r.get("valid_from")), _parse_date(r.get("valid_to"))
            if vf and vt and vf > vt:
                issues.append(_issue("INVALID_INTERVAL", f"{rid} valid_from > valid_to", path))
        except Exception as ex:
            issues.append(_issue("INVALID_DATE", f"{rid}: {ex}", path))
        if context.get("release_id") and r.get("release_id") and r["release_id"] != context["release_id"]:
            issues.append(_issue("RELEASE_MIXING", f"{rid} belongs to another release", path))

    # Explicitly unknown reference properties (epistemic wrapper) satisfy
    # "not known yet" without forcing a fabricated relationship endpoint.
    unknown_ref_slots: set[tuple[str, str]] = set()
    for ent_id, attr_name, rids in REF_CONSISTENCY:
        rids_tuple = (rids,) if isinstance(rids, str) else tuple(rids)
        for iid, e in instance_ids.items():
            if e.get("entity_id") != ent_id:
                continue
            val = (e.get("properties") or {}).get(attr_name)
            if isinstance(val, dict) and val.get("status") in UNKNOWN_STATES and val.get("status") != "known":
                for rid in rids_tuple:
                    unknown_ref_slots.add((rid, iid))

    # cardinalities (source side; max on both sides; mandatory existence on source)
    from validate_model import _parse_cardinality
    for rid, rel in model.rels.items():
        sc = _parse_cardinality(rel["source_cardinality"])
        tc = _parse_cardinality(rel["target_cardinality"])
        for sid in instance_ids:
            if instance_ids[sid]["entity_id"] != rel["source_entity"]:
                continue
            cnt = rel_counts_source[rid].get(sid, 0)
            if rel.get("optionality") == "mandatory" and sc and cnt < sc[0] and (rid, sid) not in unknown_ref_slots:
                issues.append(_issue("CARDINALITY_MANDATORY", f"{rel['semantic_name']}: {sid} has {cnt}, requires {rel['source_cardinality']}", sid))
            if sc and sc[1] is not None and cnt > sc[1]:
                issues.append(_issue("CARDINALITY_MAX", f"{rel['semantic_name']}: {sid} has {cnt}, max {sc[1]}", sid))
        for tid in instance_ids:
            if instance_ids[tid]["entity_id"] != rel["target_entity"]:
                continue
            cnt = rel_counts_target[rid].get(tid, 0)
            if tc and tc[1] is not None and cnt > tc[1]:
                issues.append(_issue("CARDINALITY_MAX", f"{rel['semantic_name']}: {tid} has {cnt} sources, max {tc[1]}", tid))

    # release isolation for entities
    ctx_release = context.get("release_id")
    if ctx_release:
        for e in entities:
            if e.get("release_id") and e["release_id"] != ctx_release:
                issues.append(_issue("RELEASE_MIXING", f"{e.get('instance_id')} belongs to another release", e.get("instance_id", "")))

    # executable business invariants
    issues.extend(_check_invariants(model, instance_ids, relationships, context))
    return issues


def assert_valid(instance: dict, model: Model | None = None):
    issues = validate_instance(instance, model)
    if issues:
        raise SemanticError(issues[0]["code"], issues[0]["message"], issues[0]["path"])


def _props(instance_ids, entity_id):
    return {iid: e.get("properties", {}) for iid, e in instance_ids.items() if e.get("entity_id") == entity_id}


REF_CONSISTENCY = [
    ("ORG-003", "unit_type_id", "REL-002"),
    ("ORG-009", "program_ref", "REL-015"),
    ("ORG-009", "agreement_document_edition_ref", "REL-017"),
    ("ORG-009", "participants", "REL-016"),
    ("PRG-004", "organization_ref", "REL-018"),
    ("PRG-004", "level_ref", "REL-020"),
    ("PRG-005", "owning_organizations", "REL-022"),
    ("PRG-005", "direction_ref", "REL-021"),
    ("PRG-007", "program_ref", "REL-024"),
    ("ADM-001", "organization_ref", "REL-030"),
    ("ADM-003", "campaign_ref", "REL-032"),
    ("ADM-003", "implementation_ref", "REL-033"),
    ("ADM-003", "direction_ref", "REL-034"),
    ("ADM-007", "campaign_ref", "REL-036"),
    ("ADM-020", "pool_ref", "REL-176"),
    ("ADM-020", "offering_ref", "REL-177"),
    ("ADM-012", "campaign_ref", "REL-049"),
    ("ADM-012", "organization_ref", "REL-050"),
    ("ADM-012", "root_node_ref", "REL-054"),
    # ADM-013.rule_set_ref is an intrinsic attribute; no canonical REL-* edge
    # currently expresses node→rule-set (REL-049 is rule-set→campaign).
    ("ADM-014", "rule_set_ref", "REL-057"),
    ("ADM-016", "rule_set_ref", "REL-061"),
    ("ADM-016", "condition_node_ref", "REL-062"),
    ("ADM-017", "rule_set_ref", "REL-063"),
    ("ADM-017", "facts_refs", "REL-064"),
    ("CUR-001", "program_ref", "REL-073"),
    ("CUR-002", "plan_ref", "REL-075"),
    ("CUR-003", "implementation_ref", "REL-077"),
    ("CUR-004", "plan_edition_ref", "REL-079"),
    ("CUR-007", "plan_edition_ref", "REL-082"),
    ("CUR-007", "assessment_forms", "REL-086"),
    ("CUR-009", "plan_edition_ref", "REL-089"),
    ("CUR-009", "item_refs", "REL-090"),
    ("CUR-010", "cohort_ref", "REL-091"),
    ("CUR-010", "selected_items", "REL-093"),
    ("CLS-002", "taxonomy_ref", "REL-097"),
    ("CLS-003", "taxonomy_version_ref", "REL-098"),
    ("CLS-004", "taxonomy_version_ref", "REL-100"),
    ("CLS-005", "run_ref", "REL-101"),
    ("CLS-005", "category_refs", "REL-102"),
    ("PRV-002", "source_ref", "REL-106"),
    ("PRV-004", "document_ref", "REL-107"),
    ("PRV-005", "edition_ref", "REL-110"),
    ("PRV-006", "artifact_ref", "REL-112"),
    ("PRV-008", "claim_ref", "REL-115"),
    ("PRV-010", "claim_refs", "REL-120"),
    ("PRV-010", "decision_ref", ("REL-121", "REL-178")),
    ("ADM-013", "achievement_rule_ref", "REL-183"),
    ("IDN-002", "decision_ref", "REL-135"),
    ("CAR-002", "test_ref", "REL-136"),
    ("CAR-003", "test_version_ref", "REL-137"),
    ("CAR-004", "question_ref", "REL-138"),
    ("CAR-005", "test_version_ref", "REL-139"),
    ("CAR-006", "run_ref", "REL-140"),
    ("CAR-008", "test_result_ref", "REL-142"),
    ("CAR-008", "algorithm_version_ref", "REL-143"),
    ("CAR-008", "academic_data_release_ref", "REL-144"),
    ("CAR-008", "implementation_ref", "REL-145"),
    ("CAR-009", "release_ref", "REL-147"),
    ("CAR-009", "algorithm_version_ref", "REL-148"),
    ("CAR-009", "retention_policy_ref", "REL-149"),
    ("CAR-011", "promotion_ref", "REL-153"),
    ("GOV-004", "author_ref", "REL-156"),
    ("GOV-005", "proposal_ref", "REL-157"),
    ("GOV-006", "proposal_ref", "REL-158"),
    ("GOV-006", "reviewer_ref", "REL-159"),
    ("GOV-007", "actor_ref", "REL-160"),
    ("PUB-002", "release_ref", "REL-166"),
    ("PUB-003", "release_ref", "REL-167"),
    ("PUB-003", "decision_ref", "REL-169"),
    ("EXT-002", "vocabulary_ref", "REL-170"),
]


def _known_scalar(value):
    """Return a scalar known value or None if the value is an epistemic wrapper."""
    if isinstance(value, dict) and "status" in value:
        if value.get("status") == "known" and "value" in value:
            return value["value"]
        return None
    return value


def _ref_values(value):
    if isinstance(value, dict):
        if value.get("status") in {"unknown", "not_stated", "not_applicable", "withheld"}:
            return None
        if "value" in value:
            value = value["value"]
    if isinstance(value, list):
        return {x for x in value if isinstance(x, str)}
    if isinstance(value, str):
        return {value}
    return None


def _check_ref_consistency(instance_ids: dict, relationships: list[dict]) -> list[dict]:
    issues = []
    rel_targets = defaultdict(lambda: defaultdict(set))
    for r in relationships:
        rid = r.get("relationship_id")
        sid = r.get("source_id")
        tid = r.get("target_id")
        if rid and sid and tid:
            rel_targets[rid][sid].add(tid)
    for entity_id, attr_name, rids in REF_CONSISTENCY:
        if isinstance(rids, str):
            rids = (rids,)
        for iid, e in instance_ids.items():
            if e.get("entity_id") != entity_id:
                continue
            props = e.get("properties") or {}
            linked = set()
            for rid in rids:
                linked |= rel_targets[rid].get(iid, set())
            if attr_name not in props:
                if linked:
                    issues.append(_issue("INV-REF-001", f"{iid}.{attr_name} missing while {rids} exists", iid))
                continue
            values = _ref_values(props.get(attr_name))
            if values is None:
                if linked:
                    issues.append(_issue("INV-REF-001", f"{iid}.{attr_name} unknown but {rids} links {sorted(linked)}", iid))
                continue
            if values != linked:
                issues.append(_issue("INV-REF-001", f"{iid}.{attr_name} {sorted(values)} != {rids} {sorted(linked)}", iid))
    return issues


def _unwrap_plain(value):
    if isinstance(value, dict) and "status" in value:
        if value.get("status") == "known":
            return value.get("value")
        return None
    return value


def _unwrap_refs(value):
    vals = _ref_values(value)
    return sorted(vals) if vals else []


def _period_props_to_flat(vp: Any) -> dict:
    if not isinstance(vp, dict):
        return {"period_status": "unknown"}
    if vp.get("unknown") is True or vp.get("status") in UNKNOWN_STATES:
        return {"period_status": "unknown"}
    out: dict[str, Any] = {}
    if "start" in vp or "end" in vp:
        out["valid_from"] = vp.get("start")
        out["valid_to"] = vp.get("end")
    elif "valid_from" in vp or "valid_to" in vp:
        out["valid_from"] = vp.get("valid_from")
        out["valid_to"] = vp.get("valid_to")
    else:
        # No bounds at all: only an explicit open flag can make it known.
        out["valid_from"] = None
        out["valid_to"] = None
    out["open_start"] = vp.get("open_start") is True
    out["open_end"] = vp.get("open_end") is True
    if out["valid_from"] is None and not out["open_start"]:
        out["period_status"] = "unknown"
    if out["valid_to"] is None and not out["open_end"]:
        out["period_status"] = "unknown"
    return out


def _allocation_record_from_props(aid: str, p: dict) -> dict:
    rec = {
        "id": aid,
        "quantity": p.get("quantity"),
        "quantity_semantics": p.get("quantity_semantics"),
        "seat_semantics": p.get("seat_semantics"),
        "distribution_kind": p.get("distribution_kind"),
        "target_scope_type": p.get("target_scope_type"),
        "target_refs": _unwrap_refs(p.get("target_refs")),
        "status": p.get("status"),
        "parent_allocation_ref": _unwrap_plain(p.get("parent_allocation_ref")) if not isinstance(p.get("parent_allocation_ref"), list) else p.get("parent_allocation_ref"),
    }
    ben = _unwrap_refs(p.get("beneficiary_refs"))
    if ben:
        rec["beneficiary_refs"] = ben
    for key in ("campaign_ref", "funding_type_ref", "quota_type_ref", "basis_ref", "organization_ref", "level_ref", "study_form", "stage_ref"):
        if key in p:
            val = _unwrap_plain(p.get(key))
            if val is not None:
                rec[key] = val
    if isinstance(rec.get("parent_allocation_ref"), list):
        rec["parent_allocation_ref"] = rec["parent_allocation_ref"][0] if rec["parent_allocation_ref"] else None
    rec.update(_period_props_to_flat(p.get("valid_period")))
    return rec


def _overlap_record_from_props(oid: str, p: dict) -> dict:
    rec = {
        "id": oid,
        "allocation_a_ref": _unwrap_plain(p.get("allocation_a_ref")),
        "allocation_b_ref": _unwrap_plain(p.get("allocation_b_ref")),
        "overlap_kind": p.get("overlap_kind"),
        "subset_direction": p.get("subset_direction"),
        "status": p.get("status") or "accepted",
    }
    rec.update(_period_props_to_flat(p.get("valid_period")))
    return rec


def _check_aggregates_common_oracle(
    allocations: dict[str, dict],
    overlaps: dict[str, dict],
    aggregates: dict[str, dict],
) -> list[dict]:
    """Validate saved ADM-010 aggregates with the single reference oracle.

    The validator does not re-implement summation.  It converts the instance
    into the common allocation/overlap representation and compares status,
    bounds, completeness, included set and rule version with the result of
    ``place_aggregation.aggregate_places``.  A missing proof of scope, ignored
    overlap, unknown-as-number, wrong rule version, inappropriate included
    allocation, period/campaign leakage or funding/quota mismatch is rejected.
    """
    issues: list[dict] = []
    alloc_records = [_allocation_record_from_props(aid, p) for aid, p in sorted(allocations.items())]
    overlap_records = [_overlap_record_from_props(oid, p) for oid, p in sorted(overlaps.items())]
    for oid, p in sorted(overlaps.items()):
        if p.get("overlap_kind") == "subset" and not p.get("subset_direction"):
            issues.append(_issue("INV-ADM-002", f"{oid}: subset relation without explicit subset_direction", oid))
    for agg_id, agg in sorted(aggregates.items()):
        if agg.get("rule_version") != AGGREGATION_RULE_VERSION:
            issues.append(_issue("INV-ADM-002", f"{agg_id}: aggregation rule_version {agg.get('rule_version')!r} != {AGGREGATION_RULE_VERSION}", agg_id))
        targets = _unwrap_refs(agg.get("query_targets"))
        if not targets:
            issues.append(_issue("INV-ADM-002", f"{agg_id}: aggregation without query targets/scope proof", agg_id))
            continue
        q_ctx_raw = agg.get("query_context")
        if isinstance(q_ctx_raw, dict) and "status" in q_ctx_raw and "known" not in q_ctx_raw:
            issues.append(_issue("INV-ADM-002", f"{agg_id}: aggregation query context is unknown/not structured", agg_id))
            q_ctx = {}
        elif isinstance(q_ctx_raw, dict):
            q_ctx = {}
            for k, v in q_ctx_raw.items():
                if k == "status" and v in UNKNOWN_STATES:
                    continue
                q_ctx[k] = _unwrap_plain(v)
        else:
            q_ctx = {}
        q = {
            "query_kind": agg.get("query_kind"),
            "target_ids": targets,
            "context": q_ctx,
            "as_of": q_ctx.get("as_of"),
        }
        try:
            result = aggregate_places(alloc_records, q, overlap_records)
        except (AllocationInputError, ValueError) as e:
            issues.append(_issue("INV-ADM-002", f"{agg_id}: aggregation query invalid: {e}", agg_id))
            continue
        if result["status"] != agg.get("aggregation_status"):
            issues.append(_issue(
                "INV-ADM-002",
                f"{agg_id}: saved status {agg.get('aggregation_status')!r} != oracle {result['status']!r} ({','.join(result.get('reasons', []))})",
                agg_id,
            ))
        if result.get("completeness") != agg.get("completeness"):
            issues.append(_issue(
                "INV-ADM-002",
                f"{agg_id}: completeness {agg.get('completeness')!r} != oracle {result.get('completeness')!r}",
                agg_id,
            ))
        saved_inc = set(_unwrap_refs(agg.get("included_allocations")))
        oracle_inc = set(result.get("included", []))
        if saved_inc != oracle_inc:
            issues.append(_issue(
                "INV-ADM-002",
                f"{agg_id}: included allocations {sorted(saved_inc)} != oracle {sorted(oracle_inc)}",
                agg_id,
            ))

        def saved_num(field: str) -> tuple[bool, Any]:
            raw = agg.get(field)
            if isinstance(raw, dict) and "status" in raw:
                if raw.get("status") == "known":
                    return True, raw.get("value")
                return False, None
            if raw is None:
                return False, None
            return True, raw

        def check_number(field: str, expected: Any | None, required: bool = False) -> None:
            known, val = saved_num(field)
            if expected is None:
                if known:
                    issues.append(_issue("INV-ADM-002", f"{agg_id}: {field}={val!r} must not be a numeric value for status {result['status']}", agg_id))
            else:
                if not known:
                    if required:
                        issues.append(_issue("INV-ADM-002", f"{agg_id}: missing known {field}; oracle expects {expected}", agg_id))
                elif isinstance(val, bool) or not isinstance(val, int) or val != expected:
                    issues.append(_issue("INV-ADM-002", f"{agg_id}: {field}={val!r} != oracle {expected}", agg_id))

        check_number("value", result.get("value"), required=result["status"] == "exact")
        # Lower bound: required for partial_lower_bound; for exact must equal
        # value if present; for indeterminate optional but if present must match
        # the justified oracle bound (oracle bounds are also exposed in reasons).
        if result["status"] == "partial_lower_bound":
            check_number("lower_bound", result.get("lower_bound"), required=True)
        elif result["status"] == "exact":
            known_lb, lb = saved_num("lower_bound")
            if known_lb and lb != result.get("value"):
                issues.append(_issue("INV-ADM-002", f"{agg_id}: lower_bound={lb!r} != exact value {result.get('value')}", agg_id))
        else:
            check_number("lower_bound", result.get("lower_bound"), required=False)
        check_number("upper_bound", result.get("upper_bound"), required=False)
    return issues


def _check_invariants(model: Model, instance_ids: dict, relationships: list[dict], context: dict) -> list[dict]:
    issues = _check_ref_consistency(instance_ids, relationships)
    # ORG-005 administrative cycles
    org_relations = _props(instance_ids, "ORG-005")
    for iid, p in org_relations.items():
        if not p.get("relation_kind"):
            issues.append(_issue("INV-ORG-001", f"{iid}: relation_kind missing", iid))
        src = next((e for e in ("from_organization_id", "from_unit_id") if p.get(e)), None)
        tgt = next((e for e in ("to_organization_id", "to_unit_id") if p.get(e)), None)
        if not src or not tgt:
            issues.append(_issue("INV-ORG-001", f"{iid}: relation endpoints missing", iid))
    adj = defaultdict(set)
    for iid, p in org_relations.items():
        if p.get("relation_kind") != "administrative_subordination":
            continue
        a = p.get("from_unit_id") or p.get("from_organization_id")
        b = p.get("to_unit_id") or p.get("to_organization_id")
        if a and b:
            if a == b:
                issues.append(_issue("INV-ORG-003", f"{iid}: self-subordination", iid))
            adj[a].add(b)
    visiting, visited = set(), set()
    def dfs(n):
        if n in visiting:
            return True
        if n in visited:
            return False
        visiting.add(n)
        for m in adj.get(n, []):
            if dfs(m):
                return True
        visiting.remove(n)
        visited.add(n)
        return False
    if any(dfs(n) for n in list(adj)):
        issues.append(_issue("INV-ORG-003", "administrative subordination cycle", "ORG-005"))
    # joint program participants / agreement
    for pid, p in _props(instance_ids, "PRG-005").items():
        if p.get("program_kind") == "joint":
            owners = p.get("owning_organizations") or []
            if len(owners) < 2:
                issues.append(_issue("INV-ORG-004", f"{pid}: joint program requires >=2 owning organizations", pid))
            agreements = [iid for iid, ap in _props(instance_ids, "ORG-009").items() if ap.get("program_ref") == pid]
            if not agreements:
                issues.append(_issue("INV-ORG-004", f"{pid}: joint program requires agreement", pid))
    # requirement trees and exceptions
    rule_sets = _props(instance_ids, "ADM-012")
    nodes_by_rs = defaultdict(list)
    node_rs = {}
    for nid, n in _props(instance_ids, "ADM-013").items():
        rs = n.get("rule_set_ref")
        nodes_by_rs[rs].append({"id": nid, "node_id": nid, **n})
        node_rs[nid] = rs
    for rs_id, rs in rule_sets.items():
        try:
            validate_tree({"rule_set_ref": rs_id, "root_node_ref": rs.get("root_node_ref")}, nodes_by_rs.get(rs_id, []))
        except RuleTreeError as e:
            issues.append(_issue("INV-ADM-003", f"{rs_id}: {e}", rs_id))
    for ex_id, ex in _props(instance_ids, "ADM-014").items():
        if not ex.get("source_ref"):
            issues.append(_issue("INV-ADM-004", f"{ex_id}: exception has no source/evidence", ex_id))
        if ex.get("target_node_ref") and node_rs.get(ex.get("target_node_ref")) not in (None, ex.get("rule_set_ref")):
            issues.append(_issue("INV-ADM-004", f"{ex_id}: target node belongs to another rule set", ex_id))
    # allocation and aggregation
    allocations = _props(instance_ids, "ADM-008")
    for aid, a in allocations.items():
        sem = a.get("seat_semantics")
        if sem == "quota_component" and not a.get("parent_allocation_ref"):
            issues.append(_issue("INV-ADM-001", f"{aid}: quota component without parent allocation", aid))
        if a.get("distribution_kind") in {"child_allocation"} and not a.get("parent_allocation_ref"):
            issues.append(_issue("INV-ADM-001", f"{aid}: child allocation without parent", aid))
        if a.get("distribution_kind") in {"joint_competition", "intersecting"} and not a.get("overlap_group_ref"):
            # overlapping kinds need an explicit overlap group or relation
            issues.append(_issue("INV-ADM-001", f"{aid}: overlap kind without overlap group", aid))
        if sem == "pool_capacity" and not a.get("beneficiary_refs") and not a.get("target_refs"):
            issues.append(_issue("INV-ADM-001", f"{aid}: pool capacity without served targets", aid))
    overlaps = _props(instance_ids, "ADM-009")
    issues.extend(_check_aggregates_common_oracle(allocations, overlaps, _props(instance_ids, "ADM-010")))
    # curriculum duplicate and plan status
    items_by_plan = defaultdict(list)
    for iid, item in _props(instance_ids, "CUR-007").items():
        pe_values = _ref_values(item.get("plan_edition_ref"))
        pe = next(iter(pe_values)) if pe_values and len(pe_values) == 1 else None
        items_by_plan[pe].append((iid, item))
        if item.get("identity_status") not in {"unique", "ambiguous", "unverified"}:
            issues.append(_issue("INV-CUR-001", f"{iid}: invalid identity_status", iid))
    groups = defaultdict(list)
    for pe, items in items_by_plan.items():
        for iid, item in items:
            dvals = _ref_values(item.get("discipline_ref")) | _ref_values(item.get("content_ref")) if False else _ref_values(item.get("discipline_ref"))
            disc = next(iter(dvals)) if dvals and len(dvals) == 1 else (item.get("component_kind") if not dvals else str(sorted(dvals)))
            sem = item.get("semester")
            groups[(pe, disc, sem)].append((iid, item))
        ordinals = [item.get("ordinal") for _, item in items]
        if len(ordinals) != len(set(ordinals)):
            issues.append(_issue("INV-CUR-002", f"{pe}: duplicate curriculum item ordinal", pe))
    for key, group in groups.items():
        if len(group) > 1 and not any(item.get("identity_status") == "ambiguous" for _, item in group):
            issues.append(_issue("INV-CUR-001", f"{key}: duplicate discipline/semester without ambiguous flag", str(key)))
    plans = _props(instance_ids, "CUR-001")
    editions = _props(instance_ids, "CUR-002")
    plan_items = defaultdict(int)
    for pe, items in items_by_plan.items():
        plan = editions.get(pe, {}).get("plan_ref")
        plan_items[plan] += len(items)
    for pid, p in plans.items():
        if p.get("status") == "parsed" and plan_items.get(pid, 0) == 0:
            issues.append(_issue("INV-CUR-003", f"{pid}: parsed plan has no curriculum items", pid))
        if p.get("status") == "unavailable" and plan_items.get(pid, 0) > 0:
            issues.append(_issue("INV-CUR-003", f"{pid}: unavailable plan still has curriculum items", pid))
    # classification
    for cid, c in _props(instance_ids, "CLS-005").items():
        if c.get("review_status") == "approved" and _ref_values(c.get("decision_ref")) is None:
            issues.append(_issue("INV-CLS-001", f"{cid}: approved classification requires known decision", cid))
        if c.get("review_status") == "rejected" and _ref_values(c.get("decision_ref")) is None:
            issues.append(_issue("INV-CLS-001", f"{cid}: rejected classification requires known decision", cid))
    cats = _props(instance_ids, "CLS-003")
    for cid, c in cats.items():
        parent_set = _ref_values(c.get("parent_category_ref"))
        parent = next(iter(parent_set)) if parent_set and len(parent_set) == 1 else None
        if parent:
            if parent not in cats:
                issues.append(_issue("INV-CLS-002", f"{cid}: unknown parent category", cid))
            elif cats[parent].get("taxonomy_version_ref") != c.get("taxonomy_version_ref"):
                issues.append(_issue("INV-CLS-002", f"{cid}: parent from another taxonomy version", cid))
    # category cycles (follow scalar references, including known-wrapper values)
    def _one_ref(v):
        vals = _ref_values(v)
        return next(iter(vals)) if vals and len(vals) == 1 else None
    def cat_dfs(cid, seen):
        if cid in seen:
            return True
        seen.add(cid)
        p = _one_ref(cats.get(cid, {}).get("parent_category_ref"))
        return bool(p and cat_dfs(p, seen))
    if any(cat_dfs(cid, set()) for cid in cats):
        issues.append(_issue("INV-CLS-002", "taxonomy category cycle", "CLS-003"))
    # provenance
    for fid, f in _props(instance_ids, "PRV-010").items():
        if _ref_values(f.get("decision_ref")) is None:
            issues.append(_issue("INV-PRV-001", f"{fid}: accepted fact without known decision/rule basis", fid))
        if _ref_values(f.get("claim_refs")) is None:
            issues.append(_issue("INV-PRV-001", f"{fid}: accepted fact without claim", fid))
    contradictions = _props(instance_ids, "PRV-009")
    for cid, c in contradictions.items():
        if len(c.get("claim_refs") or []) < 2:
            issues.append(_issue("INV-PRV-004", f"{cid}: contradiction needs >=2 claims", cid))
        if c.get("status") in {"resolved", "dismissed"} and not (_ref_values(c.get("decision_ref")) or c.get("resolution_note")):
            issues.append(_issue("INV-PRV-004", f"{cid}: resolved/dismissed contradiction needs decision/rule", cid))
    # concurrent accepted values for same subject/predicate/scope with overlapping validity
    facts = _props(instance_ids, "PRV-010")
    by_key = defaultdict(list)
    for fid, f in facts.items():
        if f.get("status") != "accepted":
            continue
        key = (str(_ref_values(f.get("subject_ref"))), f.get("predicate"), tuple(sorted(_ref_values(f.get("scope_refs")) or [])))
        by_key[key].append((fid, f))
    for key, group in by_key.items():
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                if str(group[i][1].get("accepted_value")) != str(group[j][1].get("accepted_value")):
                    a = group[i][1].get("valid_period") if isinstance(group[i][1].get("valid_period"), dict) else {}
                    b = group[j][1].get("valid_period") if isinstance(group[j][1].get("valid_period"), dict) else {}
                    if not _intervals_disjoint(a, b):
                        issues.append(_issue("INV-TMP-002", f"{group[i][0]}/{group[j][0]}: concurrent different accepted values without supersession", key[0] or ""))
    # recommendation / saved result
    releases = _props(instance_ids, "PUB-001")
    recs = _props(instance_ids, "CAR-008")
    for rid, r in recs.items():
        rr = r.get("academic_data_release_ref")
        refs = [r.get("academic_data_release_ref"), r.get("algorithm_version_ref"), r.get("implementation_ref")]
        def present(v):
            return _ref_values(v) is not None
        if r.get("status") == "active" and not all(present(v) for v in refs):
            issues.append(_issue("INV-CAR-001", f"{rid}: active recommendation lacks versions", rid))
        elif rr in releases and releases[rr].get("status") in {"archived", "retracted"} and r.get("status") == "active":
            issues.append(_issue("INV-CAR-001", f"{rid}: active recommendation points to inactive release", rid))
    saved = _props(instance_ids, "CAR-009")
    for sid, s in saved.items():
        def present(v):
            return _ref_values(v) is not None
        if s.get("status") == "active" and not (present(s.get("release_ref")) and present(s.get("algorithm_version_ref")) and present(s.get("retention_policy_ref"))):
            issues.append(_issue("INV-CAR-002", f"{sid}: active saved result lacks release/algorithm/retention", sid))
        if s.get("status") == "revoked" and not s.get("revoked_at"):
            issues.append(_issue("INV-CAR-002", f"{sid}: revoked without revoked_at", sid))
    # promotion disclosure
    promos = _props(instance_ids, "CAR-010")
    proms = _props(instance_ids, "CAR-011")
    for pid, p in proms.items():
        if p.get("ranking_effect") and not p.get("disclosure_text"):
            issues.append(_issue("INV-CAR-003", f"{pid}: ranking promotion without disclosure", pid))
    # publication
    acts = _props(instance_ids, "PUB-002")
    active_by_scope = defaultdict(list)
    # One active release per effective organization scope; activation events are
    # not the primary source of release activity (a release can be active without
    # a just-created event record in the fixture).
    active_releases = defaultdict(list)
    for rid, rel in releases.items():
        if rel.get("status") == "active":
            active_releases[str(_ref_values(rel.get("scope_org_ref")))].append(rid)
    for org, ids in active_releases.items():
        if len(ids) > 1:
            issues.append(_issue("INV-PUB-001", f"multiple active releases for scope {org}: {ids}", org or "PUB-001"))
    for pid, p in _props(instance_ids, "PUB-003").items():
        if p.get("status") == "published" and not (_ref_values(p.get("release_ref")) or _ref_values(p.get("decision_ref"))):
            issues.append(_issue("INV-PUB-002", f"{pid}: publication lacks release/decision", pid))
        if p.get("status") == "retracted" and not p.get("retraction_reason"):
            issues.append(_issue("INV-PUB-002", f"{pid}: retraction lacks reason", pid))
    # extensions
    for xid, x in _props(instance_ids, "EXT-003").items():
        if x.get("status") == "approved" and _ref_values(x.get("approved_by_decision_ref")) is None:
            issues.append(_issue("INV-EXT-001", f"{xid}: approved extension lacks decision", xid))
    return issues


def _intervals_disjoint(a: dict, b: dict) -> bool:
    try:
        a1, a2 = _parse_date(a.get("valid_from")), _parse_date(a.get("valid_to"))
        b1, b2 = _parse_date(b.get("valid_from")), _parse_date(b.get("valid_to"))
    except Exception:
        return False
    if a2 is None or b2 is None:
        return False
    return a2 <= b1 or b2 <= a1


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("instance")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    with open(args.instance, encoding="utf-8") as f:
        inst = json.load(f)
    issues = validate_instance(inst)
    if args.json:
        print(json.dumps({"ok": not issues, "issues": issues}, ensure_ascii=False, indent=2))
    else:
        print(f"issues: {len(issues)}")
        for x in issues:
            print(f"  {x['code']} {x['path']}: {x['message']}")
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
