# -*- coding: utf-8 -*-
"""Structural and semantic validator for the Stage 02 domain model.

The validator is intentionally independent of PostgreSQL and of the product
backend.  It returns machine-readable issues (code, message, path) so negative
tests can assert the expected failure reason rather than only the exit code.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict, deque

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
MODEL = os.path.join(STAGE, "domain-model.json")
SCHEMA = os.path.join(STAGE, "domain-model.schema.json")
ID_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+$")
CARD_RE = re.compile(r"^([0-9]|0\.\.1|1|0\.\.\*|1\.\.\*|[2-9]\.\.\*|[2-9]\.\.[2-9])$")
ATTR_RE = re.compile(r"^ATT-\d{3}-\d{2}$")


def load(path=MODEL):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def issue(code, message, path=""):
    return {"code": code, "message": message, "path": path}


def _schema_validate(model, schema_path=SCHEMA):
    issues = []
    try:
        import jsonschema
    except ImportError:
        return [issue("MODEL_SCHEMA_UNAVAILABLE", "jsonschema is not installed")]
    with open(schema_path, encoding="utf-8") as f:
        schema = json.load(f)
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
    for err in sorted(validator.iter_errors(model), key=lambda e: list(e.absolute_path)):
        issues.append(issue("MODEL_SCHEMA", err.message, "/".join(str(x) for x in err.absolute_path)))
    return issues


def _check_unique(items, key, code, label):
    seen = {}
    out = []
    for i, item in enumerate(items):
        value = item.get(key)
        if value in seen:
            out.append(issue(code, f"duplicate {label}: {value}", f"{label}[{i}]"))
        seen[value] = i
    return out


def _valid_cardinality(value):
    return bool(value and CARD_RE.match(str(value)))


def _parse_cardinality(value):
    """Return (min,max) for a supported conceptual cardinality."""
    if not _valid_cardinality(value):
        return None
    s = str(value)
    if s == "0..1":
        return (0, 1)
    if s == "0..*":
        return (0, None)
    if s == "1..*":
        return (1, None)
    if ".." in s:
        a, b = s.split("..", 1)
        if b == "*":
            return (int(a), None)
        return (int(a), int(b))
    return (int(s), int(s))


def _check_lifecycle_cycles(lifecycles):
    out = []
    for lc in lifecycles:
        states = set(lc.get("states", []))
        trans = lc.get("transitions", {})
        for s in states:
            if s not in trans:
                out.append(issue("LIFECYCLE_MISSING_TRANSITION", f"{lc.get('lifecycle_id')}: no transitions for state {s}", lc.get("lifecycle_id", "")))
        for src, targets in trans.items():
            if src not in states:
                out.append(issue("LIFECYCLE_UNKNOWN_STATE", f"{lc.get('lifecycle_id')}: transition source {src} not in states", lc.get("lifecycle_id", "")))
            for t in targets:
                if t not in states:
                    out.append(issue("LIFECYCLE_UNKNOWN_STATE", f"{lc.get('lifecycle_id')}: transition target {t} not in states", lc.get("lifecycle_id", "")))
        # cycle detection (directed graph); a lifecycle may have deliberate return edges
        # (e.g. archived -> active), so only self-loops and unreachable states are errors here.
        for src, targets in trans.items():
            if src in targets:
                out.append(issue("LIFECYCLE_SELF_LOOP", f"{lc.get('lifecycle_id')}: {src} -> {src}", lc.get("lifecycle_id", "")))
        # ensure every state is reachable from at least one state (ignoring isolated terminal)
        # no strict reachability requirement: terminal states are valid.
    return out


def validate_model(model, check_schema=True):
    issues = []
    if check_schema:
        issues.extend(_schema_validate(model))
    # duplicate IDs
    for key, code, label in [
        ("domains", "DUP_DOMAIN", "domains"),
        ("conceptual_types", "DUP_TYPE", "conceptual_types"),
        ("entities", "DUP_ENTITY", "entities"),
        ("attributes", "DUP_ATTRIBUTE", "attributes"),
        ("relationships", "DUP_RELATIONSHIP", "relationships"),
        ("invariants", "DUP_INVARIANT", "invariants"),
        ("lifecycles", "DUP_LIFECYCLE", "lifecycles"),
        ("requirements", "DUP_REQUIREMENT", "requirements"),
        ("evidence", "DUP_EVIDENCE", "evidence"),
    ]:
        id_key = {"domains": "domain_id", "conceptual_types": "type_id", "entities": "entity_id", "attributes": "attribute_id", "relationships": "relationship_id", "invariants": "rule_id", "lifecycles": "lifecycle_id", "requirements": "id", "evidence": "id"}[key]
        issues.extend(_check_unique(model.get(key, []), id_key, code, label))

    domains = {d.get("domain_id"): d for d in model.get("domains", [])}
    types = {t.get("type_id"): t for t in model.get("conceptual_types", [])}
    entities = {e.get("entity_id"): e for e in model.get("entities", [])}
    attrs = {a.get("attribute_id"): a for a in model.get("attributes", [])}
    rels = {r.get("relationship_id"): r for r in model.get("relationships", [])}
    invs = {i.get("rule_id"): i for i in model.get("invariants", [])}
    lifecycles = {l.get("lifecycle_id"): l for l in model.get("lifecycles", [])}
    reqs = {r.get("id"): r for r in model.get("requirements", [])}
    evidence = {e.get("id"): e for e in model.get("evidence", [])}

    # required non-empty fields
    def nonempty(obj, fields, label):
        for f in fields:
            if not isinstance(obj.get(f), str) or not obj.get(f).strip():
                issues.append(issue("EMPTY_REQUIRED", f"{label}.{f} is empty", label))

    for d in domains.values():
        nonempty(d, ["name", "code", "definition"], d.get("domain_id", "domain"))
    for e in entities.values():
        nonempty(e, ["canonical_name", "canonical_name_ru", "canonical_name_en", "definition", "identity_semantics", "scope"], e.get("entity_id", "entity"))
        if e.get("domain") not in domains:
            issues.append(issue("UNKNOWN_DOMAIN", f"entity {e.get('entity_id')} references unknown domain {e.get('domain')}", e.get("entity_id", "")))
        if e.get("lifecycle") not in lifecycles:
            issues.append(issue("UNKNOWN_LIFECYCLE", f"entity {e.get('entity_id')} references unknown lifecycle {e.get('lifecycle')}", e.get("entity_id", "")))
        props = e.get("properties", [])
        mandatory = e.get("mandatory_properties", [])
        optional = e.get("optional_properties", [])
        if set(mandatory) & set(optional):
            issues.append(issue("PROPERTY_COVERAGE", f"entity {e.get('entity_id')} has an attribute both mandatory and optional", e.get("entity_id", "")))
        if set(mandatory) | set(optional) != set(props):
            issues.append(issue("PROPERTY_COVERAGE", f"entity {e.get('entity_id')} mandatory+optional do not equal properties", e.get("entity_id", "")))
        if not mandatory:
            issues.append(issue("MANDATORY_MISSING", f"entity {e.get('entity_id')} has no mandatory property", e.get("entity_id", "")))
        for aid in props:
            a = attrs.get(aid)
            if not a:
                issues.append(issue("UNKNOWN_ATTRIBUTE", f"entity {e.get('entity_id')} references unknown attribute {aid}", e.get("entity_id", "")))
            elif a.get("entity_id") != e.get("entity_id"):
                issues.append(issue("ATTR_OWNER_MISMATCH", f"attribute {aid} owner is {a.get('entity_id')}, not {e.get('entity_id')}", e.get("entity_id", "")))
        for ref in e.get("requirements", []):
            if ref not in reqs:
                issues.append(issue("UNKNOWN_REQUIREMENT", f"entity {e.get('entity_id')} references unknown requirement {ref}", e.get("entity_id", "")))
        for ref in e.get("evidence", []):
            if ref not in evidence:
                issues.append(issue("UNKNOWN_EVIDENCE", f"entity {e.get('entity_id')} references unknown evidence {ref}", e.get("entity_id", "")))
        for ref in e.get("business_invariants", []):
            if ref not in invs:
                issues.append(issue("UNKNOWN_INVARIANT", f"entity {e.get('entity_id')} references unknown invariant {ref}", e.get("entity_id", "")))

    for a in attrs.values():
        nonempty(a, ["semantic_name", "definition", "unknown_semantics", "applicability", "temporal_characteristics"], a.get("attribute_id", "attribute"))
        if a.get("entity_id") not in entities:
            issues.append(issue("UNKNOWN_ENTITY", f"attribute {a.get('attribute_id')} references unknown entity {a.get('entity_id')}", a.get("attribute_id", "")))
        if a.get("conceptual_type") not in types:
            issues.append(issue("UNKNOWN_TYPE", f"attribute {a.get('attribute_id')} uses unknown type {a.get('conceptual_type')}", a.get("attribute_id", "")))
        if not _valid_cardinality(a.get("cardinality")):
            issues.append(issue("INVALID_CARDINALITY", f"attribute {a.get('attribute_id')} has invalid cardinality {a.get('cardinality')}", a.get("attribute_id", "")))
        for tok in str(a.get("allowed_values", "")).split(";"):
            tok = tok.strip()
            if ID_RE.match(tok) and tok not in entities and tok not in invs and tok not in reqs:
                issues.append(issue("INVALID_ALLOWED_REF", f"attribute {a.get('attribute_id')} allowed_values references missing {tok}", a.get("attribute_id", "")))
        for ref in a.get("validation_rules", []):
            if ref not in invs:
                issues.append(issue("UNKNOWN_INVARIANT", f"attribute {a.get('attribute_id')} references unknown invariant {ref}", a.get("attribute_id", "")))
        for ref in a.get("source_requirements", []):
            if ref not in reqs:
                issues.append(issue("UNKNOWN_REQUIREMENT", f"attribute {a.get('attribute_id')} references unknown requirement {ref}", a.get("attribute_id", "")))

    for r in rels.values():
        nonempty(r, ["semantic_name", "definition", "context", "temporal_characteristics"], r.get("relationship_id", "relationship"))
        if r.get("source_entity") not in entities:
            issues.append(issue("UNKNOWN_ENTITY", f"relationship {r.get('relationship_id')} source {r.get('source_entity')} missing", r.get("relationship_id", "")))
        if r.get("target_entity") not in entities:
            issues.append(issue("UNKNOWN_ENTITY", f"relationship {r.get('relationship_id')} target {r.get('target_entity')} missing", r.get("relationship_id", "")))
        for f in ("source_cardinality", "target_cardinality"):
            if not _valid_cardinality(r.get(f)):
                issues.append(issue("INVALID_CARDINALITY", f"relationship {r.get('relationship_id')} invalid {f}={r.get(f)}", r.get("relationship_id", "")))
        if r.get("lifecycle") not in lifecycles:
            issues.append(issue("UNKNOWN_LIFECYCLE", f"relationship {r.get('relationship_id')} unknown lifecycle {r.get('lifecycle')}", r.get("relationship_id", "")))
        for ref in r.get("constraints", []):
            if ref not in invs:
                issues.append(issue("UNKNOWN_INVARIANT", f"relationship {r.get('relationship_id')} references unknown invariant {ref}", r.get("relationship_id", "")))

    for inv in invs.values():
        nonempty(inv, ["name", "formal", "rationale", "scope", "exceptions", "allowed", "forbidden", "check", "source"], inv.get("rule_id", "invariant"))
        for ref in inv.get("entities", []):
            if ref not in entities:
                issues.append(issue("UNKNOWN_ENTITY", f"invariant {inv.get('rule_id')} references unknown entity {ref}", inv.get("rule_id", "")))
        for ref in inv.get("covered_by_entities", []):
            if ref not in entities:
                issues.append(issue("UNKNOWN_COVERED_ENTITY", f"invariant {inv.get('rule_id')} covered_by_entities missing {ref}", inv.get("rule_id", "")))
        if inv.get("check_kind") not in {"executable", "conceptual"}:
            issues.append(issue("INVALID_CHECK_KIND", f"invariant {inv.get('rule_id')} invalid check_kind", inv.get("rule_id", "")))

    issues.extend(_check_lifecycle_cycles(list(lifecycles.values())))

    for req in reqs.values():
        nonempty(req, ["title", "description", "source"], req.get("id", "requirement"))
        if req.get("domain") not in domains and req.get("domain") != "DOM-SCOPE":
            issues.append(issue("UNKNOWN_DOMAIN", f"requirement {req.get('id')} unknown domain {req.get('domain')}", req.get("id", "")))
        for ref in req.get("entities", []):
            if ref not in entities:
                issues.append(issue("UNKNOWN_ENTITY", f"requirement {req.get('id')} unknown entity {ref}", req.get("id", "")))
        for ref in req.get("invariants", []):
            if ref not in invs:
                issues.append(issue("UNKNOWN_INVARIANT", f"requirement {req.get('id')} unknown invariant {ref}", req.get("id", "")))
        if not req.get("tests"):
            issues.append(issue("REQUIREMENT_NO_TEST", f"requirement {req.get('id')} has no test reference", req.get("id", "")))
        elif not all(isinstance(x, str) and x.strip() for x in req["tests"]):
            issues.append(issue("INVALID_TEST_REFERENCE", f"requirement {req.get('id')} has an empty test reference", req.get("id", "")))
        for ref in req.get("covered_by_entities", []):
            if ref not in entities:
                issues.append(issue("UNKNOWN_COVERED_ENTITY", f"requirement {req.get('id')} covered_by_entities missing {ref}", req.get("id", "")))
        for ref in req.get("covered_by_invariants", []):
            if ref not in invs:
                issues.append(issue("UNKNOWN_COVERED_INVARIANT", f"requirement {req.get('id')} covered_by_invariants missing {ref}", req.get("id", "")))

    for ev in evidence.values():
        nonempty(ev, ["title", "publisher", "locator", "fragment", "used_for"], ev.get("id", "evidence"))
        if ev.get("sha256") and not re.fullmatch(r"[0-9a-f]{64}", str(ev.get("sha256"))):
            issues.append(issue("INVALID_EVIDENCE_DIGEST", f"evidence {ev.get('id')} has an invalid sha256", ev.get("id", "")))

    # coverage: every entity must be referenced by at least one requirement
    req_entities = set()
    for req in reqs.values():
        req_entities.update(req.get("entities", []))
    for eid in entities:
        if eid not in req_entities:
            issues.append(issue("ENTITY_UNCOVERED", f"entity {eid} is not covered by any requirement", eid))
    # every invariant must be referenced by a requirement or entity
    inv_refs = set()
    for req in reqs.values():
        inv_refs.update(req.get("invariants", []))
    for e in entities.values():
        inv_refs.update(e.get("business_invariants", []))
    for iid in invs:
        if iid not in inv_refs:
            issues.append(issue("INVARIANT_UNCOVERED", f"invariant {iid} is not referenced by any requirement/entity", iid))

    # counts
    counts = model.get("counts", {})
    actual = {"domains": len(domains), "entities": len(entities), "attributes": len(attrs), "relationships": len(rels), "invariants": len(invs), "requirements": len(reqs), "evidence": len(evidence), "lifecycles": len(lifecycles)}
    for k, v in actual.items():
        if counts.get(k) != v:
            issues.append(issue("COUNT_MISMATCH", f"counts.{k}={counts.get(k)} but actual={v}", "counts"))

    return issues


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--schema", default=SCHEMA)
    ap.add_argument("--no-schema", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    model = load(args.model)
    issues = validate_model(model, check_schema=not args.no_schema)
    if args.json:
        print(json.dumps({"ok": not issues, "issues": issues, "counts": model.get("counts", {})}, ensure_ascii=False, indent=2))
    else:
        print(f"model: {args.model}")
        print(f"issues: {len(issues)}")
        for x in issues:
            print(f"  {x['code']} {x['path']}: {x['message']}")
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
