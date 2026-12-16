# -*- coding: utf-8 -*-
"""Stage 03 logical model and artifact validator.

Checks structural schema, unique IDs, references, conceptual/attribute/relationship/
invariant/requirement coverage, ownership conflicts, temporal/history/provenance/
access/publication policies, dependency cycles, module boundaries and CSV
cross-artifact consistency. Designed for machine-readable negative tests.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

CARD_RE = re.compile(r"^([0-9]|0\.\.1|1|0\.\.\*|1\.\.\*|[2-9]\.\.\*|[2-9]\.\.[2-9])$")
LID_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
MODULE_RE = re.compile(r"^MOD-[A-Z0-9-]+$")
ENTITY_RE = re.compile(r"^[A-Z]+-[0-9]{3}$")

ALLOWED_REPRESENTATION = {
    "canonical_relation", "relationship_relation", "value_object", "typed_nested_value",
    "vocabulary", "specialized_structure", "observation", "assertion", "event",
    "derived_view", "external_reference", "optional_extension", "deferred_component",
}
ALLOWED_PUBLICATION = {
    "canonical_release", "optional_release", "derived_not_canonical", "internal_workflow",
    "restricted_evidence", "personal_minimized", "operational_not_published",
    "analytics_not_release", "deferred_not_published",
}
ALLOWED_EXTENSION = {"closed_core", "vocabulary_extensible", "typed_extension_allowed",
                     "optional_extension", "deferred", "derived_projection"}
ALLOWED_TEMPORAL_MODES = {"master_data", "valid_time_fact", "bitemporal_fact", "versioned_definition",
                          "event_log", "derived_snapshot", "workflow_state", "operational_control",
                          "deferred_no_storage", "static_reference", "personal_snapshot"}
ALLOWED_ADOPTION = {"IMPLEMENT", "CONDITIONAL", "DEFER", "REJECT", "NOT_APPLICABLE"}

# Module ownership boundaries: allowed domains for components representing concepts.
MODULE_ALLOWED_DOMAINS = {
    "MOD-ACADEMIC-CORE": {"DOM-ORG", "DOM-PRG"},
    "MOD-ADMISSION": {"DOM-ADM"},
    "MOD-CURRICULUM": {"DOM-CUR"},
    "MOD-CLASSIFICATION": {"DOM-CLS"},
    "MOD-PROVENANCE": {"DOM-PRV"},
    "MOD-IDENTITY": {"DOM-IDN", "DOM-ORG"},
    "MOD-INGESTION": set(),
    "MOD-EDITORIAL": {"DOM-GOV"},
    "MOD-PUBLICATION": {"DOM-PUB"},
    "MOD-RECOMMENDATION": {"DOM-CAR"},
    "MOD-SAVED-RESULTS": {"DOM-CAR"},
    "MOD-SEARCH": set(),
    "MOD-ANALYTICS": {"DOM-GOV"},
    "MOD-ACCESS": {"DOM-GOV"},
    "MOD-EXTENSIONS": {"DOM-EXT", "DOM-ORG", "DOM-PRG", "DOM-ADM", "DOM-CUR", "DOM-EVT"},
    "MOD-TEMPORAL": set(),
}

# Critical components requiring provenance (assertions/observations/relations/events and key facts)
CRITICAL_PROVENANCE_CONCEPTS = {
    "ADM-008", "ADM-009", "ADM-012", "ADM-014", "ADM-016", "ADM-018", "ADM-019",
    "CUR-002", "CUR-006", "CLS-005",
    "PRV-002", "PRV-003", "PRV-004", "PRV-005", "PRV-006", "PRV-007", "PRV-008", "PRV-009", "PRV-010",
    "ORG-005", "ORG-007", "ORG-008", "ORG-009", "PRG-008", "IDN-001", "IDN-002",
    "CAR-008", "CAR-009", "PUB-001", "PUB-002", "PUB-003", "GOV-004", "GOV-005", "GOV-006", "GOV-007",
    "EXT-003",
}
CRITICAL_PROVENANCE_CLASSES = {"assertion", "observation", "relationship", "event"}


def issue(code: str, message: str, path: str = "") -> dict:
    return {"code": code, "message": message, "path": path}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_csv(path: Path):
    if not path.exists():
        return None
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def validate(stage_dir: Path, stage02_dir: Path, repo_dir: Path, check_contracts: bool = True) -> dict:
    issues: list[dict] = []
    stage_dir = Path(stage_dir)
    stage02_dir = Path(stage02_dir)
    repo_dir = Path(repo_dir)
    model_path = stage_dir / "logical-model.json"
    schema_path = stage_dir / "logical-model.schema.json"
    if not model_path.exists():
        return {"ok": False, "issues": [issue("MISSING_MODEL_FILE", "logical-model.json not found", str(model_path))], "counts": {}}
    try:
        model = load_json(model_path)
    except Exception as e:
        return {"ok": False, "issues": [issue("INVALID_MODEL_JSON", str(e), str(model_path))], "counts": {}}

    # 1. JSON Schema
    if schema_path.exists():
        try:
            import jsonschema
            schema = load_json(schema_path)
            v = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
            for err in sorted(v.iter_errors(model), key=lambda e: list(e.absolute_path)):
                issues.append(issue("SCHEMA_INVALID", err.message, "/".join(str(x) for x in err.absolute_path)))
        except ImportError:
            issues.append(issue("SCHEMA_VALIDATOR_UNAVAILABLE", "jsonschema is not installed"))
        except Exception as e:
            issues.append(issue("SCHEMA_ERROR", str(e), str(schema_path)))
    else:
        issues.append(issue("MISSING_SCHEMA_FILE", "logical-model.schema.json not found", str(schema_path)))

    # Load Stage 02 domain model and artefacts
    d02_path = stage02_dir / "domain-model.json"
    if not d02_path.exists():
        issues.append(issue("MISSING_STAGE02_MODEL", "Stage 02 domain-model.json not found", str(d02_path)))
        d02 = {"entities": [], "attributes": [], "relationships": [], "invariants": [], "requirements": []}
    else:
        d02 = load_json(d02_path)
    entities = {e["entity_id"]: e for e in d02.get("entities", [])}
    attributes = d02.get("attributes", [])
    attr_by_id = {a["attribute_id"]: a for a in attributes}
    rels02 = d02.get("relationships", [])
    rel02_by_id = {r["relationship_id"]: r for r in rels02}
    invariants = {i["rule_id"]: i for i in d02.get("invariants", [])}
    requirements = {r["id"]: r for r in d02.get("requirements", [])}
    evidence_ids = {e["id"] for e in d02.get("evidence", [])}
    domain_by_entity = {e["entity_id"]: e["domain"] for e in entities.values()}

    components = model.get("components", [])
    modules = model.get("modules", [])
    lrels = model.get("logical_relationships", [])

    # 2. Unique IDs
    module_ids = []
    for i, m in enumerate(modules):
        mid = m.get("module_id")
        if mid in module_ids:
            issues.append(issue("DUPLICATE_MODULE_ID", f"duplicate module_id {mid}", f"modules[{i}]"))
        module_ids.append(mid)
    module_set = set(module_ids)
    mods_expected = {"MOD-ACADEMIC-CORE","MOD-ADMISSION","MOD-CURRICULUM","MOD-CLASSIFICATION","MOD-PROVENANCE",
                     "MOD-IDENTITY","MOD-TEMPORAL","MOD-INGESTION","MOD-EDITORIAL","MOD-PUBLICATION",
                     "MOD-RECOMMENDATION","MOD-SAVED-RESULTS","MOD-SEARCH","MOD-ANALYTICS","MOD-ACCESS","MOD-EXTENSIONS"}
    if module_set != mods_expected:
        issues.append(issue("MODULE_SET_MISMATCH", f"modules must be 16 expected ids; missing={sorted(mods_expected-module_set)} extra={sorted(module_set-mods_expected)}", "modules"))

    comp_by_id = {}
    entity_claims = defaultdict(list)
    attr_claims = defaultdict(list)
    for i, c in enumerate(components):
        lid = c.get("logical_id")
        p = f"components[{i}]"
        if not isinstance(lid, str) or not LID_RE.match(lid):
            issues.append(issue("INVALID_LOGICAL_ID", f"invalid logical_id {lid!r}", p))
        if lid in comp_by_id:
            issues.append(issue("DUPLICATE_COMPONENT_ID", f"duplicate logical component id {lid}", p))
        comp_by_id[lid] = c
        mid = c.get("module_id")
        if mid not in module_set:
            issues.append(issue("UNKNOWN_MODULE", f"component {lid} references unknown module {mid}", p))
        owner = c.get("canonical_owner")
        if owner not in module_set:
            issues.append(issue("UNKNOWN_OWNER", f"component {lid} canonical_owner unknown {owner}", p))
        if owner != mid:
            issues.append(issue("CONFLICTING_CANONICAL_OWNER", f"component {lid} canonical_owner {owner} != module_id {mid}; one owner per component required", p))
        rep = c.get("representation_kind")
        if rep not in ALLOWED_REPRESENTATION:
            issues.append(issue("UNSUPPORTED_REPRESENTATION_KIND", f"{lid}: unsupported representation_kind {rep!r}", p))
        # conceptual entities
        ces = c.get("conceptual_entities", [])
        if not isinstance(ces, list):
            issues.append(issue("INVALID_CONCEPTUAL_ENTITIES", f"{lid}: conceptual_entities must be list", p))
            ces = []
        for eid in ces:
            if eid not in entities:
                issues.append(issue("UNKNOWN_CONCEPTUAL_ENTITY", f"{lid}: unknown conceptual entity {eid}", p))
            entity_claims[eid].append(lid)
            dom = domain_by_entity.get(eid)
            if dom and mid in MODULE_ALLOWED_DOMAINS and dom not in MODULE_ALLOWED_DOMAINS[mid]:
                issues.append(issue("MODULE_BOUNDARY_VIOLATION", f"{lid}: module {mid} may not own domain {dom} conceptual entity {eid}", p))
        # attributes names unique + keys attributes exist
        attr_names = []
        la = c.get("logical_attributes", [])
        if not isinstance(la, list) or not la:
            issues.append(issue("MISSING_LOGICAL_ATTRIBUTES", f"{lid}: logical_attributes empty/invalid", p))
            la = []
        for j, a in enumerate(la):
            an = a.get("name")
            if an in attr_names:
                issues.append(issue("DUPLICATE_ATTRIBUTE", f"{lid}: duplicate logical attribute {an}", f"{p}/logical_attributes[{j}]"))
            attr_names.append(an)
            for src in a.get("source_attribute_ids", []) or []:
                if src not in attr_by_id:
                    issues.append(issue("UNKNOWN_SOURCE_ATTRIBUTE", f"{lid}: source attribute {src} missing in Stage02", f"{p}/logical_attributes[{j}]"))
                attr_claims[src].append((lid, an))
            card = a.get("cardinality")
            if not isinstance(card, str) or not CARD_RE.match(card):
                issues.append(issue("INVALID_CARDINALITY", f"{lid}.{an}: invalid cardinality {card!r}", p))
        name_set = set(attr_names)
        keys = c.get("keys", {})
        pk = keys.get("primary", []) if isinstance(keys, dict) else []
        cls = c.get("component_class")
        if cls != "deferred":
            if not pk:
                issues.append(issue("MISSING_KEY", f"{lid}: primary key is missing/empty", f"{p}/keys"))
            elif len(pk) != len(set(pk)):
                issues.append(issue("MISSING_KEY", f"{lid}: primary key contains duplicates", f"{p}/keys"))
            for k in pk:
                if k not in name_set:
                    issues.append(issue("MISSING_KEY_ATTRIBUTE", f"{lid}: primary key attribute {k} not in logical_attributes", f"{p}/keys"))
        for ak in (keys.get("alternate", []) if isinstance(keys, dict) else []):
            for k in ak:
                if k not in name_set:
                    issues.append(issue("MISSING_KEY_ATTRIBUTE", f"{lid}: alternate key attribute {k} not in logical_attributes", f"{p}/keys"))
        # temporal policy
        tp = c.get("temporal_policy")
        if not isinstance(tp, dict):
            issues.append(issue("MISSING_TEMPORAL_POLICY", f"{lid}: temporal_policy missing/not object", p))
        else:
            mode = tp.get("mode")
            if mode not in ALLOWED_TEMPORAL_MODES:
                issues.append(issue("MISSING_TEMPORAL_POLICY", f"{lid}: invalid/unknown temporal mode {mode!r}", p))
            for fld in ("correction_policy", "deletion_policy", "time_precision"):
                if not isinstance(tp.get(fld), str) or not tp.get(fld).strip():
                    issues.append(issue("MISSING_TEMPORAL_POLICY", f"{lid}: temporal_policy.{fld} empty", p))
            if not isinstance(tp.get("requires_history"), bool):
                issues.append(issue("MISSING_HISTORY_POLICY", f"{lid}: temporal_policy.requires_history not boolean", p))
            if mode == "deferred_no_storage":
                if tp.get("requires_history") is not False:
                    issues.append(issue("MISSING_HISTORY_POLICY", f"{lid}: deferred component cannot require history", p))
            elif cls in ("derived", "operational"):
                # Derived/operational components may be rebuildable/purgeable, but must still define a
                # version/publication/recompute history strategy and correction/deletion policy.
                if tp.get("requires_history") is None:
                    issues.append(issue("MISSING_HISTORY_POLICY", f"{lid}: requires_history must be explicit boolean", p))
            else:
                if tp.get("requires_history") is not True:
                    issues.append(issue("MISSING_HISTORY_POLICY", f"{lid}: component {lid} ({cls}) must require history/version policy", p))
            if mode == "bitemporal_fact":
                if tp.get("valid_time") is not True or tp.get("knowledge_time") is not True:
                    issues.append(issue("MISSING_TEMPORAL_POLICY", f"{lid}: bitemporal_fact requires valid_time=true and knowledge_time=true", p))
            if mode == "valid_time_fact" and tp.get("valid_time") is not True:
                issues.append(issue("MISSING_TEMPORAL_POLICY", f"{lid}: valid_time_fact requires valid_time=true", p))
            if cls in ("assertion", "observation") and mode in ("deferred_no_storage",):
                issues.append(issue("MISSING_HISTORY_POLICY", f"{lid}: assertion/observation cannot be deferred_no_storage", p))
        # provenance
        pp = c.get("provenance_policy")
        if not isinstance(pp, dict):
            issues.append(issue("MISSING_PROVENANCE_POLICY", f"{lid}: provenance_policy missing", p))
        else:
            if not isinstance(pp.get("required"), bool) or not isinstance(pp.get("level"), str):
                issues.append(issue("MISSING_PROVENANCE_POLICY", f"{lid}: provenance_policy required/level invalid", p))
            needs_prov = (cls in CRITICAL_PROVENANCE_CLASSES) or bool(set(ces) & CRITICAL_PROVENANCE_CONCEPTS)
            if needs_prov and not pp.get("required"):
                issues.append(issue("MISSING_PROVENANCE_POLICY", f"{lid}: critical component requires provenance_policy.required=true", p))
        # access
        ap = c.get("access_policy")
        if not isinstance(ap, dict):
            issues.append(issue("MISSING_ACCESS_POLICY", f"{lid}: access_policy missing", p))
        else:
            for fld in ("classification", "rls_scope"):
                if not isinstance(ap.get(fld), str) or not ap.get(fld).strip():
                    issues.append(issue("MISSING_ACCESS_POLICY", f"{lid}: access_policy.{fld} empty", p))
            if not isinstance(ap.get("read_roles"), list) or not isinstance(ap.get("write_roles"), list):
                issues.append(issue("MISSING_ACCESS_POLICY", f"{lid}: access_policy roles must be lists", p))
            if ap.get("classification") == "personal_minimized" and ap.get("rls_scope") in (None, "", "none"):
                issues.append(issue("MISSING_ACCESS_POLICY", f"{lid}: personal_minimized requires non-none rls_scope", p))
        # publication
        pub = c.get("publication_policy")
        if pub not in ALLOWED_PUBLICATION:
            issues.append(issue("CONFLICTING_PUBLICATION_POLICY", f"{lid}: unknown publication_policy {pub!r}", p))
        if cls == "derived" and pub in ("canonical_release", "optional_release"):
            issues.append(issue("CONFLICTING_PUBLICATION_POLICY", f"{lid}: derived component cannot be in canonical/optional manifest policy ({pub})", p))
        if cls == "deferred" and pub != "deferred_not_published":
            issues.append(issue("CONFLICTING_PUBLICATION_POLICY", f"{lid}: deferred component must be deferred_not_published", p))
        if c.get("extension_policy") not in ALLOWED_EXTENSION:
            issues.append(issue("UNSUPPORTED_EXTENSION_POLICY", f"{lid}: unsupported extension_policy {c.get('extension_policy')!r}", p))
        # derived deps and cycle graph
        for d in c.get("derived_dependencies", []) or []:
            if d not in comp_by_id and d not in [x.get("logical_id") for x in components]:
                issues.append(issue("UNKNOWN_DEPENDENCY", f"{lid}: derived dependency {d} does not exist", p))
        if cls == "derived" and not (c.get("derived_dependencies") or []):
            issues.append(issue("MISSING_DERIVED_DEPENDENCY", f"{lid}: derived component must list derived_dependencies", p))
        # invariant/requirement/evidence refs
        for inv in c.get("invariants", []) or []:
            if inv not in invariants:
                issues.append(issue("UNKNOWN_INVARIANT", f"{lid}: unknown invariant {inv}", p))
        for req in c.get("requirements", []) or []:
            if req not in requirements:
                issues.append(issue("UNKNOWN_REQUIREMENT", f"{lid}: unknown requirement {req}", p))
        for ev in c.get("evidence", []) or []:
            if ev not in evidence_ids:
                issues.append(issue("UNKNOWN_EVIDENCE", f"{lid}: unknown evidence {ev}", p))
        # constraints/policies shapes
        if not isinstance(c.get("constraints"), list) or not c.get("constraints"):
            issues.append(issue("MISSING_CONSTRAINTS", f"{lid}: constraints missing/empty", p))
        inst = c.get("identity")
        if not isinstance(inst, str) or not inst.strip():
            issues.append(issue("MISSING_IDENTITY", f"{lid}: identity description missing", p))
        lc = c.get("lifecycle")
        if not isinstance(lc, dict) or not isinstance(lc.get("states"), list) or not lc.get("states"):
            issues.append(issue("MISSING_LIFECYCLE", f"{lid}: lifecycle/states missing", p))

    # ownership conflicts: conceptual entity claimed by >1 component
    for eid, lids in entity_claims.items():
        if len(lids) > 1:
            issues.append(issue("CONFLICTING_CANONICAL_OWNER", f"conceptual entity {eid} claimed by multiple components: {lids}", "components"))
    # attribute claims: check multiple logical mapping only if conflicting components? vocabulary concept duplicates mapped to same logical vocab; distinct attr ids unique anyway.
    for aid, claims in attr_claims.items():
        if len(claims) > 1:
            targets = {(l, a) for l, a in claims}
            if len({l for l, a in claims}) > 1:
                issues.append(issue("CONFLICTING_ATTRIBUTE_OWNER", f"source attribute {aid} mapped to multiple logical components: {sorted({l for l,a in claims})}", "logical-attributes.csv"))

    # 3. Cross-coverage conceptual entities
    projection = model.get("conceptual_projection", [])
    proj_ids = []
    for i, p in enumerate(projection):
        eid = p.get("conceptual_entity_id")
        if eid in proj_ids:
            issues.append(issue("DUPLICATE_CONCEPT_PROJECTION", f"duplicate conceptual projection {eid}", f"conceptual_projection[{i}]"))
        proj_ids.append(eid)
        if eid not in entities:
            issues.append(issue("UNKNOWN_CONCEPTUAL_ENTITY", f"projection unknown conceptual entity {eid}", f"conceptual_projection[{i}]"))
        lc = p.get("logical_component")
        if lc not in comp_by_id:
            issues.append(issue("UNKNOWN_COMPONENT_REF", f"projection {eid} references missing component {lc}", f"conceptual_projection[{i}]"))
        elif eid in comp_by_id[lc].get("conceptual_entities", []):
            pass
        else:
            issues.append(issue("CONCEPT_COVERAGE_MISMATCH", f"projection {eid}->{lc} not listed in component conceptual_entities", f"conceptual_projection[{i}]"))
        if p.get("canonical_owner") not in module_set:
            issues.append(issue("UNKNOWN_OWNER", f"projection {eid} canonical_owner unknown", f"conceptual_projection[{i}]"))
    missing_proj = sorted(set(entities) - set(proj_ids))
    extra_proj = sorted(set(proj_ids) - set(entities))
    if missing_proj:
        issues.append(issue("MISSING_CONCEPT_PROJECTION", f"conceptual entities without projection: {missing_proj}", "conceptual_projection"))
    if extra_proj:
        issues.append(issue("CONCEPT_COVERAGE_MISMATCH", f"extra conceptual projections: {extra_proj}", "conceptual_projection"))
    for eid in entities:
        if eid not in entity_claims:
            issues.append(issue("MISSING_CONCEPT_PROJECTION", f"conceptual entity {eid} not represented in any component", "components"))

    # 4. Relationships
    lrel_ids = []
    lrel_by_id = {}
    for i, r in enumerate(lrels):
        p = f"logical_relationships[{i}]"
        rid = r.get("logical_relationship_id")
        if rid in lrel_ids:
            issues.append(issue("DUPLICATE_RELATIONSHIP_ID", f"duplicate logical relationship {rid}", p))
        lrel_ids.append(rid)
        lrel_by_id[rid] = r
        # id pattern covered by schema; still check
        if not re.match(r"^LREL(-[0-9]{3}|-X[0-9]{2})$", str(rid)):
            issues.append(issue("INVALID_RELATIONSHIP_ID", f"invalid relationship id {rid!r}", p))
        src, tgt = r.get("source_logical_id"), r.get("target_logical_id")
        if src not in comp_by_id:
            issues.append(issue("UNKNOWN_COMPONENT_REF", f"relationship {rid} source missing {src}", p))
        if tgt not in comp_by_id:
            issues.append(issue("UNKNOWN_COMPONENT_REF", f"relationship {rid} target missing {tgt}", p))
        c1, c2 = r.get("cardinality_source_to_target"), r.get("cardinality_target_to_source")
        if not CARD_RE.match(str(c1)) or not CARD_RE.match(str(c2)):
            issues.append(issue("INVALID_CARDINALITY", f"relationship {rid} invalid cardinalities {c1}/{c2}", p))
        if r.get("optionality") not in ("mandatory", "optional"):
            issues.append(issue("INVALID_CARDINALITY", f"relationship {rid} invalid optionality {r.get('optionality')!r}", p))
        if r.get("optionality") == "mandatory" and str(c1).startswith("0") and str(c2).startswith("0"):
            issues.append(issue("CARDINALITY_CONTRADICTION", f"relationship {rid}: mandatory relationship has optional cardinalities {c1}/{c2}", p))
        for fld in ("keys", "semantics", "temporal_applicability", "allowed_states", "deletion_handling", "constraints"):
            if not str(r.get(fld, "")).strip():
                issues.append(issue("MISSING_RELATIONSHIP_FIELD", f"relationship {rid}: field {fld} empty", p))
        crid = r.get("conceptual_relationship_id")
        if crid is not None:
            if crid not in rel02_by_id:
                issues.append(issue("UNKNOWN_CONCEPTUAL_RELATIONSHIP", f"relationship {rid} refers unknown Stage02 {crid}", p))
    # conceptual relationship coverage
    mapped02 = Counter(r.get("conceptual_relationship_id") for r in lrels if r.get("conceptual_relationship_id"))
    missing_rel = sorted(set(rel02_by_id) - set(mapped02))
    if missing_rel:
        issues.append(issue("MISSING_RELATIONSHIP_MAPPING", f"Stage02 conceptual relationships not mapped: {missing_rel[:10]}... ({len(missing_rel)})", "logical_relationships"))
    for cid, n in mapped02.items():
        if n > 1:
            issues.append(issue("DUPLICATE_RELATIONSHIP_MAPPING", f"conceptual relationship {cid} mapped {n} times", "logical_relationships"))
    # component relationships lists must reference existing LREL ids and match source/target
    for cid, c in comp_by_id.items():
        for rid in c.get("relationships", []) or []:
            if rid not in lrel_by_id:
                issues.append(issue("UNKNOWN_RELATIONSHIP_REF", f"{cid}: lists unknown relationship {rid}", "components"))
            elif cid not in (lrel_by_id[rid].get("source_logical_id"), lrel_by_id[rid].get("target_logical_id")):
                issues.append(issue("UNKNOWN_RELATIONSHIP_REF", f"{cid}: lists relationship {rid} not incident", "components"))
    # every LREL should be listed by its endpoints? optional check: report if incident not listed
    for r in lrels:
        for cid in (r.get("source_logical_id"), r.get("target_logical_id")):
            if cid in comp_by_id and r["logical_relationship_id"] not in (comp_by_id[cid].get("relationships") or []):
                issues.append(issue("UNKNOWN_RELATIONSHIP_REF", f"{cid}: incident relationship {r['logical_relationship_id']} not listed in component.relationships", "components"))

    # 5. Dependency cycle check (components + derived deps)
    graph = {}
    for cid, c in comp_by_id.items():
        graph[cid] = [d for d in (c.get("derived_dependencies") or []) if d in comp_by_id]
    visiting = set()
    visited = set()
    def dfs(node, stack):
        if node in visiting:
            cycle = stack[stack.index(node):] + [node]
            issues.append(issue("CYCLIC_DEPENDENCY", "component dependency cycle: " + " -> ".join(cycle), "derived_dependencies"))
            return
        if node in visited:
            return
        visiting.add(node)
        for nxt in graph.get(node, []):
            dfs(nxt, stack + [nxt])
        visiting.remove(node)
        visited.add(node)
    for n in list(graph):
        if n not in visited:
            dfs(n, [n])
    # module dependency cycles (parse module dependencies strings for MOD ids)
    mgraph = {}
    for m in modules:
        mid = m.get("module_id")
        deps = set(re.findall(r"MOD-[A-Z0-9-]+", str(m.get("dependencies", ""))))
        mgraph[mid] = {d for d in deps if d in module_set and d != mid}
    visiting.clear(); visited.clear()
    def mdfs(node, stack):
        if node in visiting:
            cycle = stack[stack.index(node):] + [node]
            issues.append(issue("CYCLIC_DEPENDENCY", "module dependency cycle: " + " -> ".join(cycle), "modules"))
            return
        if node in visited: return
        visiting.add(node)
        for nxt in mgraph.get(node, []):
            mdfs(nxt, stack + [nxt])
        visiting.remove(node); visited.add(node)
    for n in mgraph:
        if n not in visited: mdfs(n, [n])

    # 6. Contracts presence in model and files
    contract_ids = model.get("contracts", [])
    expected_contracts = {"identity-resolution","ingestion","fact-acceptance","temporal-query","seat-aggregation",
                          "requirement-evaluation","editorial-change","publication","projection-rebuild",
                          "semantic-search","access-revocation","extension-registration","recovery"}
    if set(contract_ids) != expected_contracts:
        issues.append(issue("MISSING_CONTRACT", f"model contracts set mismatch missing={sorted(expected_contracts-set(contract_ids))} extra={sorted(set(contract_ids)-expected_contracts)}", "contracts"))
    if check_contracts:
        cdir = stage_dir / "contracts"
        for cid in expected_contracts:
            fp = cdir / f"{cid}.json"
            if not fp.exists():
                issues.append(issue("MISSING_CONTRACT", f"contract file missing: {fp.name}", "contracts"))
            else:
                try:
                    cj = load_json(fp)
                    for fld in ("contract_id","version","status","mechanism","inputs","outputs","preconditions","postconditions","invariants","allowed_errors","idempotency","concurrency","provenance_evidence","required_tests","references"):
                        if fld not in cj or not cj.get(fld):
                            issues.append(issue("INCOMPLETE_CONTRACT", f"contract {cid} missing/empty {fld}", "contracts"))
                except Exception as e:
                    issues.append(issue("INVALID_CONTRACT_JSON", f"contract {cid}: {e}", "contracts"))

    # 7. CSV artifact cross-checks
    # conceptual-to-logical.csv
    ctl = load_csv(stage_dir / "conceptual-to-logical.csv")
    if ctl is None:
        issues.append(issue("MISSING_ARTIFACT", "conceptual-to-logical.csv missing", "conceptual-to-logical.csv"))
    else:
        ids = [r.get("conceptual_entity_id") for r in ctl]
        if len(ctl) != len(entities):
            issues.append(issue("CONCEPT_COVERAGE_MISMATCH", f"conceptual-to-logical rows {len(ctl)} != {len(entities)}", "conceptual-to-logical.csv"))
        if len(set(ids)) != len(ids):
            issues.append(issue("DUPLICATE_CONCEPT_PROJECTION", "duplicate conceptual_entity_id in conceptual-to-logical.csv", "conceptual-to-logical.csv"))
        if set(ids) != set(entities):
            issues.append(issue("MISSING_CONCEPT_PROJECTION", f"conceptual-to-logical ids mismatch", "conceptual-to-logical.csv"))
        proj_by_id = {p.get("conceptual_entity_id"): p for p in projection}
        for i, r in enumerate(ctl):
            eid = r.get("conceptual_entity_id")
            lc = r.get("logical_component")
            if lc not in comp_by_id:
                issues.append(issue("UNKNOWN_COMPONENT_REF", f"conceptual-to-logical {eid}: unknown component {lc}", f"conceptual-to-logical.csv[{i}]"))
            elif eid in proj_by_id and proj_by_id[eid].get("logical_component") != lc:
                issues.append(issue("CONCEPT_COVERAGE_MISMATCH", f"conceptual-to-logical disagrees with model projection for {eid}", "conceptual-to-logical.csv"))
            for fld in ("logical_representation","canonical_owner","storage_responsibility","identity_strategy","lifecycle_strategy","required_constraints","transformation","rationale","required_stage04_test"):
                if not str(r.get(fld, "")).strip():
                    issues.append(issue("INCOMPLETE_ARTIFACT_ROW", f"conceptual-to-logical {eid}: empty {fld}", "conceptual-to-logical.csv"))

    # logical-attributes.csv coverage of 671
    la_rows = load_csv(stage_dir / "logical-attributes.csv")
    if la_rows is None:
        issues.append(issue("MISSING_ARTIFACT", "logical-attributes.csv missing", "logical-attributes.csv"))
    else:
        src_ids = [r.get("source_attribute_id") for r in la_rows if r.get("source_attribute_id")]
        if len(set(src_ids)) != len(attr_by_id):
            issues.append(issue("MISSING_ATTRIBUTE_MAPPING", f"logical-attributes mapped source attrs {len(set(src_ids))} != {len(attr_by_id)}", "logical-attributes.csv"))
        if set(src_ids) != set(attr_by_id):
            issues.append(issue("MISSING_ATTRIBUTE_MAPPING", f"logical-attributes source ids mismatch missing={len(set(attr_by_id)-set(src_ids))} extra={len(set(src_ids)-set(attr_by_id))}", "logical-attributes.csv"))
        for i, r in enumerate(la_rows):
            if r.get("logical_id") not in comp_by_id:
                issues.append(issue("UNKNOWN_COMPONENT_REF", f"logical-attributes row {i} unknown logical_id {r.get('logical_id')}", "logical-attributes.csv"))
        # all source attributes exactly mapped to model component? compare intended concept->component
        for aid, a in attr_by_id.items():
            eid = a["entity_id"]
            if eid in entities and eid in entity_claims:
                allowed_lis = set(entity_claims[eid])
                rows = [r for r in la_rows if r.get("source_attribute_id") == aid]
                if rows and rows[0].get("logical_id") not in allowed_lis:
                    issues.append(issue("ATTRIBUTE_COMPONENT_MISMATCH", f"attribute {aid} mapped to {rows[0].get('logical_id')} not owning component(s) {allowed_lis}", "logical-attributes.csv"))

    # logical-relationships.csv
    lr_rows = load_csv(stage_dir / "logical-relationships.csv")
    if lr_rows is None:
        issues.append(issue("MISSING_ARTIFACT", "logical-relationships.csv missing", "logical-relationships.csv"))
    else:
        if len([r for r in lr_rows if r.get("conceptual_relationship_id")]) != len(rel02_by_id):
            issues.append(issue("MISSING_RELATIONSHIP_MAPPING", f"logical-relationships conceptual rows != {len(rel02_by_id)}", "logical-relationships.csv"))
        ids = [r.get("conceptual_relationship_id") for r in lr_rows if r.get("conceptual_relationship_id")]
        if len(set(ids)) != len(ids) or set(ids) != set(rel02_by_id):
            issues.append(issue("MISSING_RELATIONSHIP_MAPPING", "logical-relationships conceptual ids mismatch", "logical-relationships.csv"))
        for i, r in enumerate(lr_rows):
            if r.get("source_logical_id") not in comp_by_id or r.get("target_logical_id") not in comp_by_id:
                issues.append(issue("UNKNOWN_COMPONENT_REF", f"logical-relationships row {i} unknown component", "logical-relationships.csv"))
            if not CARD_RE.match(r.get("cardinality_source_to_target","")) or not CARD_RE.match(r.get("cardinality_target_to_source","")):
                issues.append(issue("INVALID_CARDINALITY", f"logical-relationships row {i} invalid cardinality", "logical-relationships.csv"))
            if r.get("optionality") == "mandatory" and r.get("cardinality_source_to_target","").startswith("0") and r.get("cardinality_target_to_source","").startswith("0"):
                issues.append(issue("CARDINALITY_CONTRADICTION", f"logical-relationships row {i} contradictory mandatory/optional cardinality", "logical-relationships.csv"))

    # logical-entities.csv consistency
    le_rows = load_csv(stage_dir / "logical-entities.csv")
    if le_rows is None:
        issues.append(issue("MISSING_ARTIFACT", "logical-entities.csv missing", "logical-entities.csv"))
    else:
        if len(le_rows) != len(components):
            issues.append(issue("INCOMPLETE_ARTIFACT_ROW", f"logical-entities rows {len(le_rows)} != components {len(components)}", "logical-entities.csv"))
        if {r.get("logical_id") for r in le_rows} != set(comp_by_id):
            issues.append(issue("UNKNOWN_COMPONENT_REF", "logical-entities ids mismatch components", "logical-entities.csv"))

    # invariant-enforcement.csv
    ie_rows = load_csv(stage_dir / "invariant-enforcement.csv")
    if ie_rows is None:
        issues.append(issue("MISSING_ARTIFACT", "invariant-enforcement.csv missing", "invariant-enforcement.csv"))
    else:
        ie_ids = [r.get("invariant_id") for r in ie_rows]
        if len(ie_rows) != len(invariants) or set(ie_ids) != set(invariants):
            issues.append(issue("MISSING_INVARIANT_COVERAGE", f"invariant-enforcement rows {len(ie_rows)}/ids mismatch {len(invariants)}", "invariant-enforcement.csv"))
        if len(set(ie_ids)) != len(ie_ids):
            issues.append(issue("DUPLICATE_INVARIANT", "duplicate invariant_id in invariant-enforcement.csv", "invariant-enforcement.csv"))
        for r in ie_rows:
            iid = r.get("invariant_id")
            inv = invariants.get(iid)
            if inv is not None:
                is_exec = inv.get("executable") is True or str(inv.get("executable")).lower() == "true"
                expected_cls = "executable_reference" if is_exec else "conceptual_or_partial"
                if r.get("classification") != expected_cls:
                    issues.append(issue("INVARIANT_CLASSIFICATION_MISMATCH", f"invariant {iid} classification {r.get('classification')} != {expected_cls}", "invariant-enforcement.csv"))
            for fld in ("canonical_mechanism","secondary_safety","enforcement_level","verification_method","negative_scenario","stage04_required","residual_status"):
                if not str(r.get(fld, "")).strip():
                    issues.append(issue("INCOMPLETE_ARTIFACT_ROW", f"invariant-enforcement {iid}: empty {fld}", "invariant-enforcement.csv"))
        # component union coverage of invariants
        covered = {inv for c in components for inv in (c.get("invariants") or [])}
        if set(invariants) - covered:
            issues.append(issue("MISSING_INVARIANT_COVERAGE", f"invariants not referenced by any component: {sorted(set(invariants)-covered)}", "components"))

    # requirements traceability
    rt_rows = load_csv(stage_dir / "requirements-traceability.csv")
    if rt_rows is None:
        issues.append(issue("MISSING_ARTIFACT", "requirements-traceability.csv missing", "requirements-traceability.csv"))
    else:
        if len(rt_rows) != len(requirements) or {r.get("requirement_id") for r in rt_rows} != set(requirements):
            issues.append(issue("MISSING_REQUIREMENT_COVERAGE", f"requirements-traceability rows {len(rt_rows)}/ids mismatch {len(requirements)}", "requirements-traceability.csv"))
        for r in rt_rows:
            for cid in [x for x in r.get("logical_components","").split(";") if x]:
                if cid not in comp_by_id:
                    issues.append(issue("UNKNOWN_COMPONENT_REF", f"requirements-traceability {r.get('requirement_id')} unknown component {cid}", "requirements-traceability.csv"))
        covered = {req for c in components for req in (c.get("requirements") or [])}
        if set(requirements) - covered:
            issues.append(issue("MISSING_REQUIREMENT_COVERAGE", f"requirements not referenced by any component: {sorted(set(requirements)-covered)}", "components"))

    # problem traceability
    pt_rows = load_csv(stage_dir / "problem-traceability.csv")
    prob_reg_path = repo_dir / "db-v2" / "stage-01" / "problem-register.csv"
    if prob_reg_path.exists():
        prob_ids = {r["problem_id"] for r in load_csv(prob_reg_path)}
        if pt_rows is None:
            issues.append(issue("MISSING_ARTIFACT", "problem-traceability.csv missing", "problem-traceability.csv"))
        else:
            pids = [r.get("problem_id") for r in pt_rows]
            if set(pids) != prob_ids or len(pids) != len(prob_ids):
                issues.append(issue("MISSING_PROBLEM_COVERAGE", f"problem-traceability ids mismatch Stage01 public register: missing={sorted(prob_ids-set(pids))} extra={sorted(set(pids)-prob_ids)}", "problem-traceability.csv"))
            for r in pt_rows:
                for fld in ("architectural_mechanism","logical_components","expected_outcome","verification_method","closure_stage"):
                    if not str(r.get(fld,"")).strip():
                        issues.append(issue("INCOMPLETE_ARTIFACT_ROW", f"problem-traceability {r.get('problem_id')}: empty {fld}", "problem-traceability.csv"))

    # hypothesis adoption
    ha_rows = load_csv(stage_dir / "hypothesis-adoption.csv")
    hyp_path = repo_dir / "stage-07" / "current.csv"
    if hyp_path.exists():
        hyp_rows = load_csv(hyp_path)
        # current.csv uses ; delimiter ru headers; load manually
        with open(hyp_path, encoding="utf-8-sig", newline="") as f:
            hyp_rows = list(csv.DictReader(f, delimiter=";"))
        hyp_status = {h["Гипотеза"]: h["Статус"] for h in hyp_rows}
        if ha_rows is None:
            issues.append(issue("MISSING_ARTIFACT", "hypothesis-adoption.csv missing", "hypothesis-adoption.csv"))
        else:
            hids = [r.get("hypothesis_id") for r in ha_rows]
            if len(ha_rows) != len(hyp_status) or set(hids) != set(hyp_status):
                issues.append(issue("MISSING_HYPOTHESIS_COVERAGE", f"hypothesis-adoption rows {len(ha_rows)}/ids mismatch {len(hyp_status)}", "hypothesis-adoption.csv"))
            for r in ha_rows:
                hid = r.get("hypothesis_id")
                if r.get("adoption_status") not in ALLOWED_ADOPTION:
                    issues.append(issue("UNSUPPORTED_ADOPTION_STATUS", f"hypothesis {hid} adoption {r.get('adoption_status')!r}", "hypothesis-adoption.csv"))
                if hid in hyp_status and r.get("research_status") != hyp_status[hid]:
                    issues.append(issue("HYPOTHESIS_STATUS_MISMATCH", f"hypothesis {hid} research_status {r.get('research_status')!r} != {hyp_status[hid]!r}", "hypothesis-adoption.csv"))
                for fld in ("research_evidence","limitations","affected_requirements","proposed_mechanism","architecture_decision","required_stage04_validation","residual_risk"):
                    if not str(r.get(fld,"")).strip():
                        issues.append(issue("INCOMPLETE_ARTIFACT_ROW", f"hypothesis {hid}: empty {fld}", "hypothesis-adoption.csv"))

    # component-matrix
    cm_rows = load_csv(stage_dir / "component-matrix.csv")
    if cm_rows is None:
        issues.append(issue("MISSING_ARTIFACT", "component-matrix.csv missing", "component-matrix.csv"))
    else:
        if len(cm_rows) != len(modules):
            issues.append(issue("INCOMPLETE_ARTIFACT_ROW", f"component-matrix rows {len(cm_rows)} != modules {len(modules)}", "component-matrix.csv"))
        if {r.get("module_id") for r in cm_rows} != module_set:
            issues.append(issue("UNKNOWN_MODULE", "component-matrix module ids mismatch model modules", "component-matrix.csv"))

    # research scenario mapping 87
    rsm = load_csv(stage_dir / "research-scenario-mapping.csv")
    if rsm is None:
        issues.append(issue("MISSING_ARTIFACT", "research-scenario-mapping.csv missing", "research-scenario-mapping.csv"))
    else:
        if len(rsm) != 87 or len({r.get("scenario_id") for r in rsm}) != 87:
            issues.append(issue("MISSING_SCENARIO_MAPPING", f"research-scenario-mapping rows/unique ids {len(rsm)} != 87", "research-scenario-mapping.csv"))
        for r in rsm:
            for comp in [x for x in r.get("logical_components","").split(";") if x and not x.startswith("MOD-") and "/" not in x]:
                if comp not in comp_by_id:
                    issues.append(issue("UNKNOWN_COMPONENT_REF", f"research scenario {r.get('scenario_id')} unknown component {comp}", "research-scenario-mapping.csv"))

    # compatibility / obligations / scenarios
    compat = load_csv(stage_dir / "compatibility-matrix.csv")
    if compat is None or len(compat) < 15:
        issues.append(issue("MISSING_ARTIFACT", "compatibility-matrix.csv missing or insufficient rows (<15)", "compatibility-matrix.csv"))
    oblig = load_csv(stage_dir / "open-obligations.csv")
    if oblig is None or len(oblig) < 15:
        issues.append(issue("MISSING_ARTIFACT", "open-obligations.csv missing or insufficient rows (<15)", "open-obligations.csv"))
    else:
        # required open obligation topic checks
        topics = " ".join((r.get("topic","") + " " + r.get("required_evidence","")) for r in oblig).lower()
        required_keywords = ["t45", "s15", "s16", "s17", "s19", "итмо", "урфу", "совместн", "таксоном", "18 conceptual", "production", "резервн", "rpo", "rto", "directus", "playwright", "классификац"]
        for kw in required_keywords:
            if kw not in topics:
                issues.append(issue("MISSING_OBLIGATION", f"open-obligations.csv missing topic keyword {kw!r}", "open-obligations.csv"))
    scen = load_csv(stage_dir / "stage04-scenarios.csv")
    if scen is None or len(scen) < 30:
        issues.append(issue("MISSING_ARTIFACT", "stage04-scenarios.csv missing or <30 scenarios", "stage04-scenarios.csv"))
    else:
        sids = [r.get("scenario_id") for r in scen]
        if len(set(sids)) != len(sids):
            issues.append(issue("DUPLICATE_SCENARIO", "duplicate scenario_id", "stage04-scenarios.csv"))
        for r in scen:
            if r.get("status") == "PASS" and "ANALYTICAL" in r.get("verification_method","") and "PROTOTYPE" not in r.get("verification_method",""):
                issues.append(issue("INVALID_SCENARIO_STATUS", f"scenario {r.get('scenario_id')} PASS only analytically verified", "stage04-scenarios.csv"))
            for fld in ("requirement_id","involved_components","initial_state","operation","expected_state","expected_result","forbidden_result","verification_method","actual_result","status","evidence"):
                if not str(r.get(fld,"")).strip():
                    issues.append(issue("INCOMPLETE_ARTIFACT_ROW", f"scenario {r.get('scenario_id')}: empty {fld}", "stage04-scenarios.csv"))

    # 8. Stage 03.1 semantic / contract / artifact consistency checks
    def _attr_names(cid):
        c = comp_by_id.get(cid)
        return {a.get("name") for a in (c or {}).get("logical_attributes", [])} if c else set()

    fact = comp_by_id.get("prv.accepted_fact")
    if not fact:
        issues.append(issue("FACT_RECEIPT_ACCEPTED_VALUE_STORED", "prv.accepted_fact component missing", "components"))
    else:
        required_receipt_attrs = {"canonical_target_ref", "canonical_version_ref", "value_digest",
                                  "value_type", "schema_version", "canonicalization_version"}
        missing_attrs = sorted(required_receipt_attrs - _attr_names("prv.accepted_fact"))
        if missing_attrs:
            issues.append(issue("FACT_RECEIPT_ACCEPTED_VALUE_STORED", f"prv.accepted_fact missing receipt canonical attrs: {missing_attrs}", "components"))
        accepted_attr = next((a for a in fact.get("logical_attributes", []) if a.get("name") == "accepted_value"), None)
        if accepted_attr and "derived_read_only" not in str(accepted_attr.get("notes", "")) and "not_stored" not in str(accepted_attr.get("notes", "")):
            issues.append(issue("FACT_RECEIPT_ACCEPTED_VALUE_STORED", "prv.accepted_fact.accepted_value must be marked derived_read_only/not_stored on receipt", "components"))
        fc = " ".join(fact.get("constraints", []))
        if "canonical_version_ref" not in fc or "value_digest" not in fc or "NEVER" not in fc.upper():
            issues.append(issue("FACT_RECEIPT_ACCEPTED_VALUE_STORED", "prv.accepted_fact constraints must forbid independent stored accepted_value and require canonical refs/digest", "components"))

    proof = comp_by_id.get("prv.completeness_proof")
    proof_fields = {"proof_status", "scope", "source_ref", "document_edition_ref", "corpus_ref",
                    "corpus_checksum", "method", "method_version", "exclusions", "review_ref",
                    "reviewed_at", "decision_ref", "confirmed_at", "invalidation_policy"}
    if not proof:
        issues.append(issue("COMPLETENESS_PROOF_INCOMPLETE", "prv.completeness_proof component missing", "components"))
    else:
        miss = sorted(proof_fields - _attr_names("prv.completeness_proof"))
        if miss:
            issues.append(issue("COMPLETENESS_PROOF_INCOMPLETE", f"prv.completeness_proof missing attributes: {miss}", "components"))
        pstates = set((proof.get("lifecycle") or {}).get("states") or [])
        expected_s = {"complete", "partial", "unknown", "contradictory", "expired", "superseded", "not_applicable"}
        if not expected_s <= pstates:
            issues.append(issue("COMPLETENESS_PROOF_INCOMPLETE", f"prv.completeness_proof lifecycle statuses incomplete: {sorted(expected_s - pstates)}", "components"))
        pc = " ".join(proof.get("constraints", [])).lower()
        for kw in ("complete", "partial", "unknown", "contradictory", "expired", "superseded", "not_applicable"):
            if kw not in pc:
                issues.append(issue("COMPLETENESS_PROOF_INCOMPLETE", f"prv.completeness_proof constraints missing status {kw}", "components"))
                break

    seat = comp_by_id.get("adm.seat_aggregate")
    if not seat:
        issues.append(issue("SEAT_V3_CONTRACT_MISMATCH", "adm.seat_aggregate missing", "components"))
    else:
        need = {"completeness_proof_ref", "completeness_proof_digest", "corpus_checksum"}
        miss = sorted(need - _attr_names("adm.seat_aggregate"))
        sc = " ".join(seat.get("constraints", []))
        if miss or "seat-aggregation-v3" not in sc or "completeness_proof_ref" not in sc:
            issues.append(issue("SEAT_V3_CONTRACT_MISMATCH", f"adm.seat_aggregate must support seat-aggregation-v3 with proof binding; missing={miss}", "components"))

    release = comp_by_id.get("pub.release")
    rel_val = comp_by_id.get("pub.release_validation")
    rel_man = comp_by_id.get("pub.release_manifest_entry")
    rel_act = comp_by_id.get("pub.release_activation")
    if not all([release, rel_val, rel_man, rel_act]):
        issues.append(issue("PUBLICATION_SPLIT_INCOMPLETE", "release/validation/manifest/activation components missing", "components"))
    else:
        rstates = set((release.get("lifecycle") or {}).get("states") or [])
        if "active" in rstates:
            issues.append(issue("RELEASE_ACTIVE_STATUS_FORBIDDEN", "pub.release lifecycle must not contain mutable active status; active is derived from activation", "components"))
        if rstates != {"draft", "validated", "archived", "retracted"}:
            issues.append(issue("PUBLICATION_SPLIT_INCOMPLETE", f"pub.release lifecycle states mismatch: {sorted(rstates)}", "components"))
        for cid, need in [
            ("pub.release_validation", {"release_ref", "manifest_digest", "validation_status", "validator_version",
                                        "manifest_entry_count", "required_component_count", "checks", "errors",
                                        "validated_at", "actor_ref", "decision_ref"}),
            ("pub.release_manifest_entry", {"release_ref", "component_id", "row_version_ref", "scope_org_ref",
                                            "content_digest", "entry_schema_version", "required"}),
            ("pub.release_activation", {"release_ref", "validation_ref", "manifest_digest", "channel", "scope"}),
        ]:
            miss = sorted(need - _attr_names(cid))
            if miss:
                issues.append(issue("PUBLICATION_SPLIT_INCOMPLETE", f"{cid} missing attributes: {miss}", "components"))
        rconstraints = " ".join(release.get("constraints", [])).lower()
        if "release_validation" not in rconstraints and "validation" not in rconstraints:
            issues.append(issue("PUBLICATION_SPLIT_INCOMPLETE", "pub.release constraints must bind validation/manifest_digest", "components"))
        if "old and new" not in (" ".join(rel_man.get("constraints", [])) + " " + " ".join(logical_relationships if False else [])).lower() and "both old and new" not in " ".join(rel_man.get("constraints", [])).lower():
            issues.append(issue("PUBLICATION_SPLIT_INCOMPLETE", "manifest constraints must require OLD and NEW status checks", "components"))

    grant = comp_by_id.get("gov.permission_grant")
    if not grant:
        issues.append(issue("ACCESS_SCOPE_INCOMPLETE", "gov.permission_grant missing", "components"))
    else:
        need = {"actor_ref", "role_ref", "permission", "organization_scope", "module_scope", "object_scope",
                "operation_scope", "release_scope", "data_status_scope", "status", "valid_period",
                "authorization_version", "decision_ref"}
        miss = sorted(need - _attr_names("gov.permission_grant"))
        gc = " ".join(grant.get("constraints", [])).lower()
        if miss or "fail" not in gc or "server" not in gc or "emit" not in gc or "not_applicable" not in gc:
            issues.append(issue("ACCESS_SCOPE_INCOMPLETE", f"gov.permission_grant fail-closed scope/period/server-identity/emit constraints incomplete; missing={miss}", "components"))

    ext_def = comp_by_id.get("ext.extension_definition")
    ext_val = comp_by_id.get("ext.typed_extension_value")
    if not ext_def or not ext_val:
        issues.append(issue("EXTENSION_CONSTRAINT_INCOMPLETE", "extension components missing", "components"))
    else:
        need_def = {"owner_scope", "cardinality", "unit", "unit_policy", "core_conflict", "canonical_payload_digest"}
        need_val = {"extension_definition_ref", "owner_component", "owner_row_ref", "status", "unit"}
        miss_d = sorted(need_def - _attr_names("ext.extension_definition"))
        miss_v = sorted(need_val - _attr_names("ext.typed_extension_value"))
        ec = " ".join(ext_def.get("constraints", [])).lower() + " " + " ".join(ext_val.get("constraints", [])).lower()
        if miss_d or miss_v or "archived" not in ec or "cardinality" not in ec or "duplicate" not in ec or "core_conflict" not in ec:
            issues.append(issue("EXTENSION_CONSTRAINT_INCOMPLETE", f"extension definition/value constraints incomplete; missing_def={miss_d} missing_val={miss_v}", "components"))

    if check_contracts:
        cdir = stage_dir / "contracts"

        def _contract_text(cid):
            fp = cdir / f"{cid}.json"
            if not fp.exists():
                return None
            try:
                return json.dumps(load_json(fp), ensure_ascii=False)
            except Exception:
                return None

        fact_txt = _contract_text("fact-acceptance") or ""
        if "canonical_version_ref" not in fact_txt or "accepted_value" not in fact_txt or ("never independent accepted_value" not in fact_txt and "NO stored accepted_value" not in fact_txt and "no stored accepted_value" not in fact_txt.lower()):
            issues.append(issue("CONTRACT_RECEIPT_MISMATCH", "fact-acceptance contract must require canonical refs/digest and forbid stored accepted_value", "contracts/fact-acceptance.json"))
        seat_txt = _contract_text("seat-aggregation") or ""
        if "seat-aggregation-v3" not in seat_txt or "completeness_proof" not in seat_txt or "seat-aggregation-v2" not in seat_txt:
            issues.append(issue("CONTRACT_V3_MISMATCH", "seat-aggregation contract must define v3 completeness proof and preserve v2", "contracts/seat-aggregation.json"))
        pub_txt = _contract_text("publication") or ""
        if "release_validation" not in pub_txt or "manifest_digest" not in pub_txt or "OLD+NEW" not in pub_txt and "OLD and NEW" not in pub_txt and "both old and new" not in pub_txt.lower():
            issues.append(issue("CONTRACT_PUBLICATION_MISMATCH", "publication contract must separate validation/activation/immutable content and bind manifest digest", "contracts/publication.json"))
        acc_txt = _contract_text("access-revocation") or ""
        if "fail-closed" not in acc_txt.lower() and "fail closed" not in acc_txt.lower() or "emit" not in acc_txt.lower() or "valid_period" not in acc_txt:
            issues.append(issue("CONTRACT_ACCESS_MISMATCH", "access-revocation contract must specify fail-closed scope, valid_period, server identity and emit gate", "contracts/access-revocation.json"))
        ext_txt = _contract_text("extension-registration") or ""
        if "cardinality" not in ext_txt or "archived" not in ext_txt or "core_conflict" not in ext_txt:
            issues.append(issue("CONTRACT_EXTENSION_MISMATCH", "extension-registration contract missing owner/cardinality/unit/archive/core conflict rules", "contracts/extension-registration.json"))
        tmp_txt = _contract_text("temporal-query") or ""
        if "unknown" not in tmp_txt.lower() or "Stage 02" not in tmp_txt and "Stage02" not in tmp_txt:
            issues.append(issue("CONTRACT_TEMPORAL_MISMATCH", "temporal-query contract must align unknown semantics with Stage02 reference", "contracts/temporal-query.json"))
        ing_txt = _contract_text("ingestion") or ""
        if "outbox" not in ing_txt.lower() or "atomic" not in ing_txt.lower():
            issues.append(issue("CONTRACT_IDEMPOTENCY_MISMATCH", "ingestion contract must specify atomic local idempotency and outbox coupling", "contracts/ingestion.json"))

    # Stage 03.1 required review artifacts
    own = load_csv(stage_dir / "canonical-ownership-review.csv")
    if own is None:
        issues.append(issue("MISSING_ARTIFACT", "canonical-ownership-review.csv missing", "canonical-ownership-review.csv"))
    else:
        own_ids = {r.get("component_id") for r in own}
        if own_ids != set(comp_by_id):
            issues.append(issue("OWNERSHIP_REVIEW_INCOMPLETE", f"canonical-ownership-review rows {len(own)}/ids mismatch components; missing={sorted(set(comp_by_id)-own_ids)[:5]}", "canonical-ownership-review.csv"))
        for r in own:
            cid = r.get("component_id")
            c = comp_by_id.get(cid)
            if c and (r.get("canonical_owner") != c.get("canonical_owner") or not str(r.get("review_status", "")).strip()):
                issues.append(issue("OWNERSHIP_REVIEW_INCOMPLETE", f"ownership review mismatch for {cid}", "canonical-ownership-review.csv"))
                break

    itc = load_csv(stage_dir / "invariant-test-coverage.csv")
    if itc is None:
        issues.append(issue("MISSING_ARTIFACT", "invariant-test-coverage.csv missing", "invariant-test-coverage.csv"))
    else:
        ids = {r.get("invariant_id") for r in itc}
        if len(itc) != len(invariants) or ids != set(invariants):
            issues.append(issue("INVARIANT_TEST_COVERAGE_INCOMPLETE", f"invariant-test-coverage rows/ids mismatch {len(itc)}/{len(invariants)}", "invariant-test-coverage.csv"))
        if any(not str(r.get("test_refs", "")).strip() for r in itc):
            issues.append(issue("INVARIANT_TEST_COVERAGE_INCOMPLETE", "invariant-test-coverage row has empty test_refs", "invariant-test-coverage.csv"))

    mc = load_csv(stage_dir / "mutation-classification.csv")
    allowed_mut_cls = {"SEMANTIC_MUTATION", "INTEGRITY_MUTATION", "SECURITY_MUTATION",
                       "TRANSACTION_MUTATION", "ERROR_CONTRACT_MUTATION", "EQUIVALENT_OR_UNPROVEN"}
    if mc is None:
        issues.append(issue("MISSING_ARTIFACT", "mutation-classification.csv missing", "mutation-classification.csv"))
    else:
        mids = {r.get("mutant_id") for r in mc}
        expected_new = {f"M{i:02d}" for i in range(21, 36)}
        if len(mc) < 35 or not expected_new <= mids:
            issues.append(issue("MUTATION_CLASSIFICATION_INCOMPLETE", f"mutation classification must cover 20 old + 15 new M21..M35; rows={len(mc)}", "mutation-classification.csv"))
        for r in mc:
            if r.get("classification") not in allowed_mut_cls or not str(r.get("observable_check", "")).strip():
                issues.append(issue("MUTATION_CLASSIFICATION_INCOMPLETE", f"mutant {r.get('mutant_id')} invalid classification/observable check", "mutation-classification.csv"))
                break

    ce = load_csv(stage_dir / "counterexamples.csv")
    if ce is None or not ce or not {"A", "B", "C", "D", "E", "F"} <= {r.get("defect_id") for r in ce}:
        issues.append(issue("COUNTEREXAMPLES_INCOMPLETE", "counterexamples.csv must exist and cover defects A-F", "counterexamples.csv"))

    df = load_csv(stage_dir / "defects-and-fixes.csv")
    if df is not None:
        dids = {r.get("defect_id") for r in df}
        if not {f"D-{i:02d}" for i in range(16, 22)} <= dids:
            issues.append(issue("DEFECTS_RESPONSE_INCOMPLETE", "defects-and-fixes.csv must include new D-16..D-21 fixes", "defects-and-fixes.csv"))

    for fname, keywords, code in [
        ("completeness-contract.md", ["complete", "partial", "unknown", "contradictory", "expired", "superseded", "not_applicable", "corpus_checksum", "exclusions", "confirmed_at", "invalidation"], "REVIEW_ARTIFACTS_INCOMPLETE"),
        ("concurrency-contract.md", ["pg_advisory_xact_lock_shared", "pg_advisory_xact_lock", "repeatable read", "emit", "residual", "outbox"], "REVIEW_ARTIFACTS_INCOMPLETE"),
        ("independent-review-response.md", ["Defect A", "Defect B", "Defect C", "Defect D", "Defect E", "Defect F"], "REVIEW_ARTIFACTS_INCOMPLETE"),
        ("architecture-complexity-review.md", [str(len(components)), str(len(lrels))], "REVIEW_ARTIFACTS_INCOMPLETE"),
    ]:
        fp = stage_dir / fname
        if not fp.exists():
            issues.append(issue(code, f"{fname} missing", fname))
        else:
            txt = fp.read_text(encoding="utf-8")
            low = txt.lower()
            for kw in keywords:
                if kw.lower() not in low:
                    issues.append(issue(code, f"{fname} missing required keyword {kw!r}", fname))
                    break

    # Mermaid basic syntax check
    for mmd_name in ("architecture.mmd", "logical-data-model.mmd"):
        fp = stage_dir / mmd_name
        if not fp.exists():
            issues.append(issue("MISSING_MERMAID", f"{mmd_name} missing", mmd_name))
        else:
            txt = fp.read_text(encoding="utf-8")
            first = txt.strip().splitlines()[0].strip()
            if first not in ("flowchart LR", "flowchart TB", "flowchart TD", "erDiagram", "graph LR"):
                issues.append(issue("INVALID_MERMAID", f"{mmd_name}: header not recognized", mmd_name))
            if first == "erDiagram":
                opens = sum(1 for ln in txt.splitlines() if ln.strip().endswith("{"))
                closes = sum(1 for ln in txt.splitlines() if ln.strip() == "}")
                if opens != closes:
                    issues.append(issue("INVALID_MERMAID", f"{mmd_name}: unbalanced entity blocks {opens}/{closes}", mmd_name))
            else:
                if txt.count("{") != txt.count("}") or txt.count("[") != txt.count("]"):
                    issues.append(issue("INVALID_MERMAID", f"{mmd_name}: unbalanced brackets", mmd_name))

    counts = {
        "modules": len(modules), "components": len(components), "logical_relationships": len(lrels),
        "conceptual_projection": len(projection), "invariant_rows": len(ie_rows or []),
        "requirement_rows": len(rt_rows or []), "problem_rows": len(pt_rows or []),
        "hypothesis_rows": len(ha_rows or []), "compatibility_rows": len(compat or []),
        "obligations": len(oblig or []), "scenarios": len(scen or []),
    }
    return {"ok": len(issues) == 0, "issues": issues, "issue_count": len(issues), "counts": counts}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--stage02", default=None)
    ap.add_argument("--repo", default=None)
    ap.add_argument("--output", default=None)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    stage_dir = Path(args.root).resolve()
    stage02_dir = Path(args.stage02).resolve() if args.stage02 else stage_dir.parent / "stage-02"
    repo_dir = Path(args.repo).resolve() if args.repo else stage_dir.parent.parent
    report = validate(stage_dir, stage02_dir, repo_dir)
    if args.output:
        Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not args.quiet:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
