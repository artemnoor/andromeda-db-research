# -*- coding: utf-8 -*-
"""Build Stage 03 machine-readable logical architecture artifacts.

Reads Stage 02 domain model (read-only) and Stage 03 definitions; writes:
logical-model.json, logical-model.schema.json, CSV projections and Mermaid.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import OrderedDict, defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE03 = HERE.parent
DBV2 = STAGE03.parent
STAGE02 = DBV2 / "stage-02"
REPO = DBV2.parent

sys.path.insert(0, str(HERE))
import stage03_defs as D  # noqa: E402

GENERATED_AT = "2026-12-16"

CONCEPT_TO_COMPONENT = {}
for _c in D.COMPONENTS:
    for _e in _c["conceptual_entities"]:
        if _e in CONCEPT_TO_COMPONENT:
            raise SystemExit(f"duplicate conceptual entity in components: {_e}")
        CONCEPT_TO_COMPONENT[_e] = _c

MODEL = json.loads((STAGE02 / "domain-model.json").read_text(encoding="utf-8"))
ENTITIES = {e["entity_id"]: e for e in MODEL["entities"]}
ATTRIBUTES = MODEL["attributes"]
RELATIONSHIPS = MODEL["relationships"]
INVARIANTS = {i["rule_id"]: i for i in MODEL["invariants"]}
REQUIREMENTS = {r["id"]: r for r in MODEL["requirements"]}
LIFECYCLES = {l["lifecycle_id"]: l for l in MODEL["lifecycles"]}
DOMAINS = {d["domain_id"]: d for d in MODEL["domains"]}
MODULES = {m["module_id"]: m for m in D.MODULES}
COMPONENTS = {c["logical_id"]: c for c in D.COMPONENTS}

missing_concepts = sorted(set(ENTITIES) - set(CONCEPT_TO_COMPONENT))
extra_concepts = sorted(set(CONCEPT_TO_COMPONENT) - set(ENTITIES))
if missing_concepts or extra_concepts:
    raise SystemExit(f"concept coverage mismatch missing={missing_concepts} extra={extra_concepts}")

# ---------------------------------------------------------------------------
# Attribute mapping
# ---------------------------------------------------------------------------
VOCAB_ATTR_MAP = {
    "ORG-004": {"code": "code", "name": "label", "definition": "description", "allowed_parent_types": "allowed_parent_value_refs"},
    "PRG-001": {"code": "code", "name": "label", "ordinal": "ordinal", "definition": "description"},
    "ADM-004": {"code": "code", "name": "label", "description": "description"},
    "ADM-005": {"code": "code", "name": "label", "scope_kind": "scope_kind", "description": "description"},
    "ADM-006": {"code": "code", "name": "label", "description": "description", "sensitive": "sensitive"},
    "ADM-021": {"code": "code", "name": "label", "description": "description", "basis_kind": "basis_kind", "status": "status"},
    "CUR-008": {"code": "code", "name": "label", "assessment_kind": "assessment_kind"},
    "EXT-002": {"vocabulary_ref": "vocabulary_ref", "code": "code", "label": "label", "parent_value_ref": "parent_value_ref",
                "valid_period": "valid_period", "organization_scope_ref": "organization_scope_ref", "status": "status"},
}

LOGICAL_TYPES = {
    "identifier": "opaque_id",
    "text": "text",
    "code": "code_string",
    "integer": "integer",
    "decimal": "decimal",
    "percentage": "percentage",
    "score": "score",
    "money": "Money(amount,currency)",
    "date": "date",
    "datetime": "timestamptz",
    "date_interval": "DateInterval",
    "boolean": "boolean",
    "enum": "enum_value",
    "reference": "entity_ref",
    "version_label": "version_label",
    "digest": "sha256_digest",
    "expression": "typed_expression",
    "workload": "Workload",
    "duration_months": "duration_months",
    "text_list": "text[]",
    "object": "typed_object",
    "unknown": "epistemic_status",
    "typed_value": "typed_value",
}

def _attr_logical_name(entity_id, semantic_name):
    if entity_id in VOCAB_ATTR_MAP:
        return VOCAB_ATTR_MAP[entity_id].get(semantic_name, semantic_name)
    return semantic_name

def _logical_type(c_type, cardinality="1"):
    base = LOGICAL_TYPES.get(c_type, "typed_value")
    if cardinality and cardinality not in ("1", ""):
        return f"collection<{base}>"
    return base

def _technical_attrs(comp):
    """Add only genuinely structural technical attributes; never duplicate."""
    out = []
    mode = comp["temporal_policy"].get("mode", "")
    if mode == "deferred_no_storage":
        return out
    out.append(("id", "identifier", "opaque_id", "1", True, "NOT NULL", "Внутренний непрозрачный стабильный идентификатор строки логического компонента (не выводится из кода/названия).", "PK"))
    if mode in ("bitemporal_fact", "valid_time_fact"):
        out += [
            ("valid_from", "date", "date", "1", False, "NULL only with explicit unknown/open flags", "Начало периода действия (полуоткрытый [valid_from, valid_to)); NULL без open-флага означает unknown, не бесконечность.", "technical temporal"),
            ("valid_to", "date", "date", "1", False, "NULL only with explicit unknown/open flags", "Конец периода действия (исключительно); NULL без open-флага означает unknown.", "technical temporal"),
            ("valid_from_open", "boolean", "boolean", "1", True, "NOT NULL default false", "Явная открытая левая граница; true не равен unknown.", "technical temporal"),
            ("valid_to_open", "boolean", "boolean", "1", True, "NOT NULL default false", "Явная открытая правая граница; true не равен unknown.", "technical temporal"),
            ("recorded_at", "datetime", "timestamptz", "1", True, "NOT NULL", "Время знания/регистрации в Андромеде (timezone-aware); known_at использует только его.", "technical temporal"),
            ("supersedes_ref", "reference", "entity_ref<same_component>", "0..1", False, "NULL для первой версии", "Ссылка на предыдущую версию; ретро-исправление добавляет версию, не мутирует старую.", "technical temporal"),
            ("retracted_at", "datetime", "timestamptz", "0..1", False, "NULL если активно", "Время отзыва (timezone-aware); отзыв — состояние/событие, не удаление.", "technical temporal"),
        ]
    elif mode == "event_log":
        out += [
            ("recorded_at", "datetime", "timestamptz", "1", True, "NOT NULL", "Время фиксации события/записи в системе; append-only, не заменяет время события.", "technical temporal"),
        ]
    elif mode in ("versioned_definition", "static_reference", "master_data"):
        out += [
            ("valid_from", "date", "date", "1", False, "NULL only with explicit unknown/open flags", "Начало периода действия/версии (полуоткрытый интервал); unknown выражается явно.", "technical temporal"),
            ("valid_to", "date", "date", "1", False, "NULL only with explicit unknown/open flags", "Конец периода действия/версии (исключительно); unknown выражается явно.", "technical temporal"),
            ("recorded_at", "datetime", "timestamptz", "1", True, "NOT NULL", "Время регистрации версии/изменения в системе.", "technical temporal"),
        ]
    elif mode in ("workflow_state", "personal_snapshot", "operational_control"):
        out += [
            ("recorded_at", "datetime", "timestamptz", "1", True, "NOT NULL", "Время регистрации версии/изменения в системе.", "technical temporal"),
        ]
    elif mode == "derived_snapshot":
        out += [
            ("computed_at", "datetime", "timestamptz", "1", True, "NOT NULL", "Время вычисления производного представления; не каноническое время знания.", "technical temporal"),
        ]
    return out

def build_logical_attributes():
    """Returns per-component unique logical attrs and source row mappings."""
    logical_attrs = {}
    csv_rows = []
    seen_source = set()
    for comp in D.COMPONENTS:
        lid = comp["logical_id"]
        merged = OrderedDict()
        for eid in comp["conceptual_entities"]:
            for a in ATTRIBUTES:
                if a["entity_id"] != eid:
                    continue
                if a["attribute_id"] in seen_source:
                    raise SystemExit(f"duplicate attribute source {a['attribute_id']}")
                seen_source.add(a["attribute_id"])
                lname = _attr_logical_name(eid, a["semantic_name"])
                # Some concepts share nested subfields inside test_question (CAR-004)
                if eid == "CAR-004":
                    lname = "answer_options." + lname
                mandatory = str(a["mandatory"]).lower() == "true"
                ctype = a["conceptual_type"]
                ltype = _logical_type(ctype, a["cardinality"])
                ldef = a["definition"]
                temporal_role = a["temporal_characteristics"]
                unknown_sem = a["unknown_semantics"]
                def _s(v):
                    if isinstance(v, list):
                        return "; ".join(str(x) for x in v)
                    return "" if v is None else str(v)
                allowed = _s(a.get("allowed_values"))
                validation = _s(a.get("validation_rules"))
                unknown_sem = _s(unknown_sem)
                row_notes = ("merged into shared vocabulary mechanism; vocabulary_ref scopes semantics" if len(comp["conceptual_entities"]) > 1 and comp["representation_kind"] == "vocabulary" else "")
                row_constraints = ("; ".join(x for x in [allowed, validation] if x) or "predicate/type registry validation")
                row_nullability = "NOT NULL" if mandatory else "NULL allowed only with explicit epistemic status when applicable"
                if eid == "PRV-010" and lname == "accepted_value":
                    ldef = "Вход операции принятия / производное чтение из канонической версии canonical_version_ref; НЕ хранится независимо в квитанции prv.accepted_fact."
                    row_notes = "derived_read_only:not_stored_on_receipt; operation input or canonical read; stored receipt has canonical_target_ref/canonical_version_ref/value_digest"
                    row_constraints = "derived read from canonical version; never persisted as independent receipt value; guarded against stored accepted_value"
                    temporal_role = "derived_read_only"
                    mandatory = False
                    row_nullability = "derived read-only; not stored on receipt"
                row = dict(
                    logical_id=lid, logical_attribute=lname,
                    source_attribute_id=a["attribute_id"], source_entity_id=eid,
                    definition=ldef, conceptual_type=ctype, logical_type=ltype,
                    cardinality=a["cardinality"], mandatory="true" if mandatory else "false",
                    nullability=row_nullability,
                    epistemic_states=unknown_sem, temporal_role=temporal_role,
                    constraints=row_constraints,
                    provenance_required="true" if comp["provenance_policy"].get("required") else "false",
                    notes=row_notes,
                    is_key="false",
                )
                csv_rows.append(row)
                if lname not in merged:
                    merged[lname] = dict(
                        name=lname, logical_type=ltype, cardinality=a["cardinality"],
                        mandatory=mandatory, nullability=row["nullability"],
                        definition=ldef, conceptual_type=ctype,
                        source_attribute_ids=[a["attribute_id"]], source_entity_ids=[eid],
                        epistemic_states=unknown_sem, temporal_role=temporal_role,
                        constraints=row["constraints"], provenance_required=row["provenance_required"] == "true",
                        is_key=False, notes=row["notes"],
                    )
                else:
                    m = merged[lname]
                    m["source_attribute_ids"].append(a["attribute_id"])
                    if eid not in m["source_entity_ids"]:
                        m["source_entity_ids"].append(eid)
                    m["mandatory"] = m["mandatory"] or mandatory
                    m["cardinality"] = m["cardinality"] if m["cardinality"] == a["cardinality"] else "1"
                    if len(m["definition"]) < len(ldef):
                        m["definition"] = ldef
                    # combine temporal roles conservatively
                    if temporal_role != m["temporal_role"]:
                        m["notes"] = (m["notes"] + "; temporal roles vary by source concept").strip("; ")
        # mechanism / receipt / control attributes (not conceptual Stage02 attrs)
        for xa in D.EXTRA_COMPONENT_ATTRIBUTES.get(lid, []):
            nm = xa["name"]
            if nm in merged:
                merged[nm]["notes"] = (merged[nm].get("notes", "") + "; mechanism attribute constraints: " + xa.get("constraints", "")).strip("; ")
                continue
            card = xa.get("cardinality", "1")
            mandatory = bool(xa.get("mandatory", False))
            merged[nm] = dict(
                name=nm, logical_type=xa["logical_type"], cardinality=card,
                mandatory=mandatory,
                nullability="NOT NULL" if mandatory else "NULL allowed only with explicit epistemic status when applicable",
                definition=xa["definition"], conceptual_type=xa.get("conceptual_type", "mechanism"),
                source_attribute_ids=[], source_entity_ids=[],
                epistemic_states="known (mechanism)" if mandatory else "explicit unknown/not_applicable where allowed",
                temporal_role=xa.get("temporal_role", "mechanism"),
                constraints=xa.get("constraints", "mechanism contract validation"),
                provenance_required=bool(comp["provenance_policy"].get("required")),
                is_key=False,
                notes="mechanism logical attribute; contract-level field with typed constraints",
            )
            csv_rows.append(dict(
                logical_id=lid, logical_attribute=nm, source_attribute_id="", source_entity_id="",
                definition=xa["definition"], conceptual_type=xa.get("conceptual_type", "mechanism"),
                logical_type=xa["logical_type"], cardinality=card, mandatory="true" if mandatory else "false",
                nullability=merged[nm]["nullability"], epistemic_states=merged[nm]["epistemic_states"],
                temporal_role=merged[nm]["temporal_role"], constraints=merged[nm]["constraints"],
                provenance_required=merged[nm]["provenance_required"] and "true" or "false",
                notes=merged[nm]["notes"], is_key="false",
            ))
        # technical attributes
        existing = set(merged)
        for (name, ctype, ltype, card, mandatory, nullability, definition, note) in _technical_attrs(comp):
            if name in existing:
                # mark key if matches
                if name == "id":
                    merged[name]["is_key"] = True
                continue
            merged[name] = dict(
                name=name, logical_type=ltype, cardinality=card, mandatory=mandatory,
                nullability=nullability, definition=definition, conceptual_type=ctype,
                source_attribute_ids=[], source_entity_ids=[], epistemic_states="known (technical)",
                temporal_role="technical", constraints=note, provenance_required=False,
                is_key=(name == "id"), notes=note,
            )
            csv_rows.append(dict(
                logical_id=lid, logical_attribute=name, source_attribute_id="", source_entity_id="",
                definition=definition, conceptual_type=ctype, logical_type=ltype,
                cardinality=card, mandatory="true" if mandatory else "false",
                nullability=nullability, epistemic_states="known (technical)",
                temporal_role="technical", constraints=note,
                provenance_required="false", notes="technical logical attribute", is_key="true" if name == "id" else "false",
            ))
        if "id" in merged:
            merged["id"]["is_key"] = True
        logical_attrs[lid] = list(merged.values())
    # Check coverage of 671 source attrs
    if len(seen_source) != len(ATTRIBUTES):
        raise SystemExit(f"not all attributes mapped: {len(seen_source)} vs {len(ATTRIBUTES)}")
    return logical_attrs, csv_rows

LOGICAL_ATTRS, ATTR_ROWS = build_logical_attributes()

def attr_names(lid):
    return {a["name"] for a in LOGICAL_ATTRS[lid]}

# Validate alternate keys until names exist; report problems for fixing.
def resolve_alt_keys():
    problems = []
    for comp in D.COMPONENTS:
        lid = comp["logical_id"]
        names = attr_names(lid)
        fixed = []
        for ak in comp.get("alternate_keys", []):
            if all(n in names for n in ak):
                fixed.append(ak)
            else:
                # try semantic_name -> logical attr? report
                problems.append((lid, ak, sorted(n for n in ak if n not in names)))
        comp["alternate_keys_resolved"] = fixed
    return problems

AK_PROBLEMS = resolve_alt_keys()
if AK_PROBLEMS:
    print("ALTERNATE KEY PROBLEMS:")
    for p in AK_PROBLEMS:
        print(" ", p)

# ---------------------------------------------------------------------------
# Build relationships mapping (190 conceptual relationships + extra mechanisms)
# ---------------------------------------------------------------------------
CARD_RE = re.compile(r"^([0-9]|0\.\.1|1|0\.\.\*|1\.\.\*|[2-9]\.\.\*|[2-9]\.\.[2-9])$")

def component_for(eid):
    return CONCEPT_TO_COMPONENT[eid]["logical_id"]

RELATION_OWNING_ENTITIES = {"ORG-005", "ORG-009", "PRG-008", "ADM-009", "ADM-020", "ADM-008", "ADM-003", "ADM-007"}

def mechanism_for(rel):
    s_ent, t_ent = rel["source_entity"], rel["target_entity"]
    src, tgt = component_for(s_ent), component_for(t_ent)
    sc, tc = rel["source_cardinality"], rel["target_cardinality"]
    if src == tgt:
        return "typed_nested_value_or_self_reference", f"{src}.id / embedded collection", "RESTRICT; версия/история, без физического удаления"
    if not CARD_RE.match(sc) or not CARD_RE.match(tc):
        raise SystemExit(f"bad cardinality {rel['relationship_id']} {sc} {tc}")
    if s_ent in ("ADM-008", "ADM-003", "ADM-007", "ADM-001", "PRG-005", "CUR-007", "CUR-009", "GOV-007", "PRV-010", "CLS-005", "CAR-008", "PUB-003"):
        # explicit typed reference collections where relationship is multivalued
        pass
    if sc.startswith(("0..*", "1..*", "2..*")) and tc.startswith(("0..*", "1..*", "2..*")):
        return "typed_reference_collection_or_associative_relation", f"{src}.id <-> {tgt}.id (+ role/period/order if relationship has attributes)", "RESTRICT; terminate period/status; never cascade delete"
    if sc.startswith(("0..*", "1..*", "2..*")):
        return "fk_on_target", f"{tgt}.{s_ent.lower().replace('-', '_')}_ref -> {src}.id", "RESTRICT; target archived/terminated, not deleted"
    if tc.startswith(("0..*", "1..*", "2..*")):
        return "fk_on_source_or_typed_collection", f"{src}.{t_ent.lower().replace('-', '_')}_ref -> {tgt}.id", "RESTRICT; referenced history retained"
    return "fk_on_source", f"{src}.{t_ent.lower().replace('-', '_')}_ref -> {tgt}.id", "RESTRICT; no cascade delete"

def rel_constraints(rel):
    base = []
    c = rel.get("constraints")
    if isinstance(c, list):
        c = "; ".join(str(x) for x in c)
    if c:
        base.append(str(c))
    if rel.get("temporal_characteristics"):
        base.append(f"temporal={rel['temporal_characteristics']}: half-open valid period; unknown boundary explicit")
    base.append("cardinality must be enforced by typed FK/collection/check; no polymorphic untyped reference")
    return "; ".join(x for x in base if x)

def make_lrel(lid, conceptual_id, src, tgt, sc, tc, optionality, mechanism, keys, semantics, temporal, allowed, deletion, constraints, notes=""):
    return dict(
        logical_relationship_id=lid, conceptual_relationship_id=conceptual_id,
        source_logical_id=src, target_logical_id=tgt,
        cardinality_source_to_target=sc, cardinality_target_to_source=tc,
        optionality=optionality, mechanism=mechanism, keys=keys,
        semantics=semantics, temporal_applicability=temporal,
        allowed_states=allowed, deletion_handling=deletion, constraints=constraints, notes=notes,
    )

LRELS = []
for i, rel in enumerate(RELATIONSHIPS, start=1):
    src, tgt = component_for(rel["source_entity"]), component_for(rel["target_entity"])
    mech, keys, deletion = mechanism_for(rel)
    temporal = rel.get("temporal_characteristics", "validity_period")
    if temporal == "validity_period":
        temporal = "valid_period DateInterval [from,to); unknown != infinity; relation kind/role applicable over period"
    LRELS.append(make_lrel(
        f"LREL-{i:03d}", rel["relationship_id"], src, tgt,
        rel["source_cardinality"], rel["target_cardinality"], rel["optionality"],
        mech, keys, f"{rel['semantic_name']}: {rel['definition']}", temporal,
        "active/terminated/accepted per target/source lifecycle; unknown explicit; historical versions retained",
        deletion, rel_constraints(rel),
        notes=("conceptual REL " + rel["relationship_id"])
    ))

# Extra mechanism relationships (logical relationships not in Stage 02 190)
EXTRA_RELS = [
    ("LREL-X01", "pub.release", "pub.release_manifest_entry", "0..*", "1", "mandatory", "fk_on_source_or_typed_collection",
     "release_manifest_entry.release_ref -> pub.release.id", "Выпуск содержит неизменяемые записи манифеста состава (component/row/digest).",
     "manifest entries immutable after release validated; release status controls", "draft/validated/archived/retracted",
     "RESTRICT; manifest archive never deleted while release retained", "UNIQUE(release_ref, component_id, row_version_ref, scope_org_ref); content_digest/entry_schema_version/required required; entry owner matches component metadata; OLD+NEW status checks; DELETE forbidden after validation"),
    ("LREL-X03", "pub.release", "pub.release_activation", "0..*", "0..1", "optional", "fk_on_source",
     "release_activation.release_ref -> pub.release.id", "Активация выпуска в области/канале; ровно одна активная на channel+scope.",
     "activation events history; active period; release invariant content status separate", "active/completed/cancelled",
     "RESTRICT; previous activation completed, never deleted", "partial UNIQUE(channel,scope) WHERE status='active'; activation requires validated release + passed validation matching manifest_digest + complete manifest/reference closure; advisory xact lock; deactivated_at>=activated_at"),
    ("LREL-X04", "pub.release", "pub.publication_event", "0..*", "0..1", "optional", "fk_on_source_or_named_scope",
     "publication_event.release_ref -> pub.release.id", "Публикация/отзыв выпуска или факта на канале.",
     "published_at/retracted_at timezone-aware; publication history immutable", "published/retracted",
     "append-only; retraction is new event/status, no delete", "decision_ref required for retract? retraction_reason required; release channel scope consistent"),
    ("LREL-X05", "gov.permission_grant", "gov.actor", "0..*", "0..1", "optional", "fk_on_source_exclusive_role_or_actor",
     "permission_grant.actor_ref -> gov.actor.id OR role_ref -> gov.role.id (type CHECK), permission_ref -> gov.permission.id",
     "Назначение роли/права субъекту в области организации/модуля/объекта/операции/выпуска/статуса.",
     "valid_period; authorization_version monotonic; revoke bumps version", "active/revoked/expired",
     "no delete; revoke/expire status retained", "exactly one actor_ref/role_ref; scope fields required; permission_code valid; revoke requires actor/reason/time"),
    ("LREL-X06", "gov.actor", "gov.editorial_proposal", "0..*", "1", "mandatory", "fk_on_target",
     "editorial_proposal.author_ref -> gov.actor.id", "Автор редакционного предложения.",
     "created_at author snapshot; actor never deleted", "proposal lifecycle", "RESTRICT; actor retained/blocked not deleted",
     "author must be authorized actor; anonymous actor cannot author canonical proposal"),
    ("LREL-X07", "gov.editorial_decision", "gov.proposal_revision", "0..*", "0..1", "optional", "typed reference collection / decision target",
     "decision.target_refs -> proposal_revision/proposal/claim/contradiction/identity_change/saved_result ids", "Решение санкционирует действие/принятие/отзыв; хранит before/after и основание.",
     "decided_at timezone-aware; immutable decision; reversal new decision", "effective/reverted", "RESTRICT; decisions never deleted; reversal references decision",
     "actor/decision_kind/rationale required; target_refs >=1 typed; reversal new decision"),
    ("LREL-X08", "cls.classification_result", "cls.classification_review", "1..*", "0..1", "mandatory", "fk_on_source_or_review_result",
     "classification_review.result_ref -> cls.classification_result.id", "Проверка/решение reviewers по результату классификации.",
     "event time reviewed_at; immutable append-only review history", "needs_review/approved/rejected",
     "append-only; prior review retained; result not deleted", "review_status in approved/rejected/needs_review; decision_ref required for approved/rejected"),
    ("LREL-X09", "car.saved_result", "car.saved_result_event", "0..*", "1", "mandatory", "fk_on_source",
     "saved_result_event.saved_result_ref -> car.saved_result.id", "Аудит событий сохранённого результата (create/resolve/revoke/expire/delete/access_denied).",
     "event time occurred_at; append-only; retention/revocation history", "recorded",
     "tombstone retained after payload deletion; no raw token/PII", "saved_result_event append-only; no raw token; delete event keeps tombstone"),
    ("LREL-X10", "search.search_document", "search.embedding", "0..*", "1", "mandatory", "fk_on_source",
     "embedding.search_document_ref -> search.search_document.id", "Подготовленный E5-вектор для поискового документа/версии текста.",
     "model/text/data version match required; stale/invalid if mismatch", "prepared/stale/invalid",
     "purgeable/rebuildable derived; no canonical deletion semantics", "vector not canonical; source_text_digest/model_version/dimensions required; access scope inherited and rechecked"),
    ("LREL-X11", "ext.extension_definition", "ext.typed_extension_value", "0..*", "1", "mandatory", "fk_on_source",
     "typed_extension_value.extension_definition_ref -> ext.extension_definition.id (approved version)",
     "Типизированное значение утверждённого расширения для объекта/версии.",
     "valid_period + recorded_at/supersedes; new version append", "draft/accepted/superseded/retracted",
     "no delete; history retained", "extension approved; conceptual_type matches one typed column; unit if quantity; applies_to owner matches"),
    ("LREL-X12", "ext.extension_definition", "ext.extension_relation", "0..*", "1", "mandatory", "fk_on_source",
     "extension_relation.extension_definition_ref -> ext.extension_definition.id (approved relation_type)",
     "Экземпляр утверждённого расширенного типа отношения между объектами.",
     "valid_period; relation kind applies_to endpoints; active over period", "draft/active/terminated/rejected",
     "terminate via period/status; no delete", "approved relation_type only; endpoint type check; cannot duplicate core relation semantically"),
    ("LREL-X13", "ing.idempotency_record", "ing.ingestion_run", "0..1", "0..*", "optional", "fk_on_target",
     "ingestion_run.idempotency_key_ref -> ing.idempotency_record.id", "Запись идемпотентности команды связывает повторные запуски с сохранённым результатом.",
     "command/payload digest; replay same digest same result; different digest conflict", "in_progress/completed/failed/conflict",
     "retention per policy; result reference immutable", "UNIQUE(command_scope,idempotency_key); same key different payload_digest -> conflict"),
    ("LREL-X14", "adm.seat_allocation", "adm.allocation_relation", "0..*", "1", "mandatory", "typed reference collection / two fk",
     "allocation_relation.allocation_a_ref/allocation_b_ref -> adm.seat_allocation.id",
     "Отношение между двумя распределениями мест (disjoint/partial/subset/equal/unknown).",
     "valid_period; bitemporal version; accepted relations conflict checked", "accepted/disputed/retracted",
     "no delete; retraction retains relation/evidence", "a<>b; subset_direction required for subset; contradictory accepted relations -> conflict"),
    ("LREL-X15", "core.org_relation", "core.joint_agreement", "0..*", "0..1", "optional", "typed reference",
     "org_relation.agreement_ref / joint_agreement participant_roles -> organization refs",
     "Академическая ответственность/участие в совместной программе могут ссылаться на соглашение.",
     "valid_period; agreement/edition period", "draft/active/terminated/unknown",
     "RESTRICT; terminate period, never delete evidence", "participants >=2 for joint agreement; agreement document edition ref or explicit unknown"),
    ("LREL-X16", "pub.release", "pub.release_validation", "0..*", "1", "mandatory", "fk_on_source",
     "release_validation.release_ref -> pub.release.id",
     "Неизменяемые записи проверки выпуска, привязанные к точному manifest_digest.",
     "append-only event time; validation digest bound to release manifest content", "passed/failed/revoked",
     "RESTRICT; failed validation retained; no delete", "release_ref + manifest_digest + status; passed requires digest match, required components complete, reference closure; activation requires latest passed validation for digest"),
    ("LREL-X17", "pub.release_validation", "pub.release_activation", "0..*", "0..1", "optional", "fk_on_source",
     "release_activation.validation_ref -> pub.release_validation.id",
     "Активация ссылается на passed-валидацию, разрешившую публикацию.",
     "activation pins validation_ref + manifest_digest at activation time", "active/completed/cancelled",
     "RESTRICT; validation retained with activation history", "validation.release_ref=release.id; validation.manifest_digest=release/activation manifest_digest; validation.status=passed and not revoked; one active per channel+scope"),
    ("LREL-X18", "prv.completeness_proof", "adm.seat_aggregate", "0..*", "0..1", "optional", "fk_on_source",
     "seat_aggregate.completeness_proof_ref -> prv.completeness_proof.id",
     "Доказательство полноты корпуса, разрешающее exact в seat-aggregation-v3.",
     "proof scope/checksum/as_of must match aggregate; immutable proof with invalidation status", "complete/partial/unknown/contradictory/expired/superseded/not_applicable",
     "RESTRICT; proof history retained; invalidation/supersede new status/version", "only complete+fresh+reviewed proof allows v3 exact; proof scope matches campaign/targets/as_of; corpus_checksum matches; v2 legacy preserved"),
]

# Validate LRELS against component ids
missing_lrel_components = sorted({r["source_logical_id"] for r in LRELS if r["source_logical_id"] not in COMPONENTS} |
                                 {r["target_logical_id"] for r in LRELS if r["target_logical_id"] not in COMPONENTS})
if missing_lrel_components:
    raise SystemExit(f"relationships point to missing components: {missing_lrel_components}")
if len(LRELS) != 190:
    raise SystemExit(f"expected 190 conceptual relationships, got {len(LRELS)}")

# ---------------------------------------------------------------------------
# Component enrichment: invariants, requirements, evidence, constraints, keys/lifecycle
# ---------------------------------------------------------------------------
def union_preserve(*lists):
    out = []
    for lst in lists:
        for x in lst or []:
            if x and x not in out:
                out.append(x)
    return out

# relationship ids associated per component
rel_ids_by_component = defaultdict(list)
for lr in LRELS:
    for cid in {lr["source_logical_id"], lr["target_logical_id"]}:
        rel_ids_by_component[cid].append(lr["logical_relationship_id"])
for extra in EXTRA_RELS:
    # format: id, src, tgt, sc, tc, opt, mech, keys, semantics, temporal, allowed, deletion, constraints
    eid, src, tgt = extra[0], extra[1], extra[2]
    rel_ids_by_component[src].append(eid)
    rel_ids_by_component[tgt].append(eid)

def extra_rel_obj(extra):
    eid, src, tgt, sc, tc, opt, mech, keys, sem, temporal, allowed, deletion, constraints = extra
    return make_lrel(eid, None, src, tgt, sc, tc, opt, mech, keys, sem, temporal, allowed, deletion, constraints, notes="logical mechanism relationship")

EXTRA_REL_OBJS = [extra_rel_obj(x) for x in EXTRA_RELS]
for x in EXTRA_REL_OBJS:
    if x["source_logical_id"] not in COMPONENTS or x["target_logical_id"] not in COMPONENTS:
        raise SystemExit(f"extra relationship bad component: {x['logical_relationship_id']}")

def concept_requirements(comp):
    reqs = list(comp.get("requirements_extra", []))
    invs = list(comp.get("invariants_extra", []))
    evs = list(comp.get("evidence_extra", []))
    for eid in comp["conceptual_entities"]:
        e = ENTITIES[eid]
        reqs = union_preserve(reqs, e["requirements"])
        invs = union_preserve(invs, e["business_invariants"])
        evs = union_preserve(evs, e["evidence"])
    # ensure required references valid
    for r in reqs:
        if r not in REQUIREMENTS: raise SystemExit(f"unknown requirement {r} in {comp['logical_id']}")
    for i in invs:
        if i not in INVARIANTS: raise SystemExit(f"unknown invariant {i} in {comp['logical_id']}")
    return reqs, invs, evs

def build_component(comp):
    lid = comp["logical_id"]
    if comp["module_id"] not in MODULES:
        raise SystemExit(f"unknown module {comp['module_id']} in {lid}")
    if comp["representation_kind"] not in D.REPRESENTATION_KINDS:
        raise SystemExit(f"bad representation kind {comp['representation_kind']} in {lid}")
    # name/definition defaults
    concepts = comp["conceptual_entities"]
    if not comp.get("definition"):
        comp["definition"] = " ".join(ENTITIES[e]["definition"] for e in concepts)
    if not comp.get("name"):
        comp["name"] = ENTITIES[concepts[0]]["canonical_name"]
    reqs, invs, evs = concept_requirements(comp)
    comp["requirements_all"] = reqs
    comp["invariants_all"] = invs
    comp["evidence_all"] = evs
    # identity description
    if concepts:
        ident_parts = []
        for eid in concepts:
            ident_parts.append(ENTITIES[eid]["identity_semantics"])
        comp["identity_text"] = " | ".join(ident_parts)
    else:
        comp["identity_text"] = comp.get("keys_note") or ("Внутренний ID строки; производная/техническая идентичность по ключу и версии." if comp["component_class"] in ("derived", "operational") else "Внутренний opaque ID + область/версия; см. keys.")
    # keys
    pk = ["id"] if any(a["name"] == "id" for a in LOGICAL_ATTRS[lid]) else []
    aks = comp.get("alternate_keys_resolved", [])
    keys = dict(primary=pk, alternate=aks)
    # constraints
    constraints = []
    constraints.append(f"PRIMARY KEY ({', '.join(pk)})" if pk else "NO PRIMARY KEY (not storage)")
    for ak in aks:
        constraints.append("ALTERNATE KEY UNIQUE (" + ", ".join(ak) + ")")
    mandatory = [a["name"] for a in LOGICAL_ATTRS[lid] if a["mandatory"] and a["name"] != "id"]
    if mandatory:
        constraints.append("NOT NULL mandatory logical attributes: " + ", ".join(mandatory[:16]) + (" ..." if len(mandatory) > 16 else ""))
    constraints += comp.get("extra_constraints", [])
    # auto temporal/provenance/access invariants
    tp = comp["temporal_policy"]
    if tp.get("mode") not in ("deferred_no_storage",):
        constraints.append(f"Temporal policy: mode={tp.get('mode')}; valid_time={tp.get('valid_time')}; knowledge_time={tp.get('knowledge_time')}; correction={tp.get('correction_policy')}")
    pp = comp["provenance_policy"]
    if pp.get("required"):
        constraints.append(f"Provenance policy: level={pp.get('level')}; evidence_required_for_acceptance={pp.get('evidence_required_for_acceptance')}; basis={pp.get('basis_fields')}")
    constraints.append(f"Publication policy: {comp['publication_policy']}")
    constraints.append(f"Access policy: classification={comp['access_policy'].get('classification')}; rls={comp['access_policy'].get('rls_scope')}")
    # lifecycle
    lifecycle_refs = []
    for eid in concepts:
        lc = ENTITIES[eid]["lifecycle"]
        if lc and lc not in lifecycle_refs:
            lifecycle_refs.append(lc)
    if comp.get("lifecycle_ref"):
        lifecycle_refs.append(comp["lifecycle_ref"])
    if comp["lifecycle_states"]:
        states = comp["lifecycle_states"]
    elif lifecycle_refs and lifecycle_refs[0] in LIFECYCLES:
        states = LIFECYCLES[lifecycle_refs[0]]["states"]
    else:
        states = ["draft", "active", "archived"] if comp["component_class"] not in ("derived", "operational") else ["derived"]
    lifecycle_obj = dict(states=states, lifecycle_refs=lifecycle_refs,
                         transitions_policy="explicit allowed transitions; invalid transitions rejected; state history retained; no destructive delete of canonical/evidence rows")
    # dependencies
    deps = comp.get("derived_dependencies", [])
    if comp["component_class"] == "derived" and not deps:
        # derive from conceptual relationships/entities in Stage 02? explicit fallback
        deps = []
    for d in deps:
        if d not in COMPONENTS:
            raise SystemExit(f"unknown dependency {d} in {lid}")
    # logical attributes in JSON: include all required fields; keep descriptions
    la = []
    for a in LOGICAL_ATTRS[lid]:
        if a["source_attribute_ids"]:
            src_ids = a["source_attribute_ids"]
        elif a["name"] == "id":
            src_ids = []
        else:
            src_ids = []
        la.append(dict(
            name=a["name"], logical_type=a["logical_type"], cardinality=a["cardinality"],
            mandatory=a["mandatory"], nullability=a["nullability"], definition=a["definition"],
            conceptual_type=a["conceptual_type"], source_attribute_ids=src_ids,
            source_entity_ids=a["source_entity_ids"], epistemic_states=a["epistemic_states"],
            temporal_role=a["temporal_role"], constraints=a["constraints"],
            provenance_required=a["provenance_required"], notes=a["notes"], is_key=a["is_key"],
        ))
    out = dict(
        logical_id=lid, module_id=comp["module_id"], name=comp["name"],
        definition=comp["definition"], representation_kind=comp["representation_kind"],
        component_class=comp["component_class"], canonical_owner=comp["module_id"],
        conceptual_entities=concepts, logical_attributes=la,
        identity=comp["identity_text"], keys=keys,
        relationships=rel_ids_by_component.get(lid, []),
        constraints=constraints,
        temporal_policy=comp["temporal_policy"],
        provenance_policy=comp["provenance_policy"],
        publication_policy=comp["publication_policy"],
        access_policy=comp["access_policy"],
        extension_policy=comp["extension_policy"],
        lifecycle=lifecycle_obj,
        derived_dependencies=deps,
        invariants=invs, requirements=reqs, evidence=evs,
        storage_responsibility=comp.get("storage_responsibility") or (
            "Канонический владелец и хранение типизированной сущности/связи/утверждения" if comp["component_class"] in ("canonical", "assertion", "observation", "relationship", "event", "dictionary", "optional") else
            ("Производное представление; не источник истины; пересобираемо" if comp["component_class"] == "derived" else
             ("Операционная/управляющая структура контура" if comp["component_class"] == "operational" else "Отложенный контракт; не инстанцируется"))),
        notes=comp.get("notes", ""),
    )
    return out

COMPONENT_OBJS = [build_component(c) for c in D.COMPONENTS]
COMP_BY_ID = {c["logical_id"]: c for c in COMPONENT_OBJS}

# Attach requirements/invariants also from requirement/invariant entity declarations
# (Stage 02 has asymmetric entity/relationship-to-requirement links; both are authoritative references).
for r in MODEL["requirements"]:
    rid = r["id"]
    for eid in r.get("entities", []):
        if eid in ENTITIES:
            cid = component_for(eid)
            if rid not in COMP_BY_ID[cid]["requirements"]:
                COMP_BY_ID[cid]["requirements"].append(rid)
            if rid not in COMPONENTS[cid]["requirements_all"]:
                COMPONENTS[cid]["requirements_all"].append(rid)
for inv in MODEL["invariants"]:
    iid = inv["rule_id"]
    for eid in inv.get("entities", []):
        if eid in ENTITIES:
            cid = component_for(eid)
            if iid not in COMP_BY_ID[cid]["invariants"]:
                COMP_BY_ID[cid]["invariants"].append(iid)
            if iid not in COMPONENTS[cid]["invariants_all"]:
                COMPONENTS[cid]["invariants_all"].append(iid)

# check all 50 invariants and 66 requirements covered by some component
covered_inv = set()
covered_req = set()
for c in COMPONENT_OBJS:
    covered_inv.update(c["invariants"])
    covered_req.update(c["requirements"])
missing_inv = sorted(set(INVARIANTS) - covered_inv)
missing_req = sorted(set(REQUIREMENTS) - covered_req)
# Fallback attach missing to relevant/global components (will be recorded explicitly in build report)
for inv in list(missing_inv):
    # attach to first relevant by scope/description; easiest attach to MOD-TEMPORAL? no component; use prv.accepted_fact if provenance else core.organization
    target = "prv.accepted_fact" if ("PRV" in inv) else ("core.organization" if "ORG" in inv else "gov.permission_grant" if "GOV" in inv else "ext.extension_definition")
    if target in COMP_BY_ID:
        COMP_BY_ID[target]["invariants"].append(inv)
        # update def component too
        COMPONENTS[target]["invariants_all"] = COMP_BY_ID[target]["invariants"]
for req in list(missing_req):
    target = "gov.analytics_event" if req == "REQ-C-01" else "core.organization"
    if target in COMP_BY_ID:
        COMP_BY_ID[target]["requirements"].append(req)
        COMPONENTS[target]["requirements_all"] = COMP_BY_ID[target]["requirements"]
covered_inv = {i for c in COMPONENT_OBJS for i in c["invariants"]}
covered_req = {r for c in COMPONENT_OBJS for r in c["requirements"]}
if missing_inv or missing_req:
    print("ATTACHED previously uncovered:", missing_inv, missing_req)

# ---------------------------------------------------------------------------
# Conceptual-to-logical projection (96 rows)
# ---------------------------------------------------------------------------
CLASS_DEFAULT_REP = {
    "CORE_REQUIRED": "самостоятельное каноническое отношение",
    "SUPPORT_REQUIRED": "самостоятельное каноническое отношение",
    "ASSERTION": "утверждение",
    "VALUE_OBJECT": "объект-значение",
    "RELATIONSHIP": "отношение между сущностями",
    "EVENT": "событие",
    "DERIVED": "производное представление",
    "OPTIONAL_EXTENSION": "необязательное расширение",
    "EXTERNAL": "внешний объект",
    "DEFERRED": "отложенный компонент",
}
JUST = {}
with open(STAGE02 / "entity-justification.csv", encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        JUST[row["entity_id"]] = row

STAGE04_TESTS = {
    "ORG-005": "SC-02/ext relations; concurrent cycle T05; T45",
    "ORG-008": "SC-03/SC-04/SC-29; identity scope tests",
    "PRG-004": "SC-03; same code ITMO/BMSTU; T01/T02",
    "PRG-005": "SC-03/SC-29; T45; joint program",
    "ADM-007": "SC-10/SC-11; AP-01/04/26",
    "ADM-008": "SC-09/SC-10/SC-11/SC-12; AP-01b/26/27/28/29",
    "ADM-009": "SC-11; AP-02/05/16/24",
    "ADM-010": "SC-10/SC-11/SC-12; AP-26/27/28/29 vs oracle",
    "ADM-012": "SC-13; old rule version replay",
    "ADM-013": "SC-13; tree shape negative",
    "ADM-014": "SC-13; independent/conflict/tie/unknown/expired",
    "ADM-018": "SC-04/SC-07/SC-08/SC-09; bitemporal tuition",
    "ADM-019": "SC-09; NULL vs 0; statistics observation",
    "ADM-020": "SC-10; repeated link metamorphic",
    "CUR-007": "duplicate/multiple forms/unknown workload; edit revision",
    "CLS-001": "SC-14; taxonomy 16/22 isolation",
    "CLS-005": "SC-14; needs_review not approved; historical migration",
    "PRV-002": "SC-06; missing/withheld artifact; archive restore",
    "PRV-006": "SC-05/SC-06; idempotent observation; LLM candidate",
    "PRV-007": "SC-04/SC-07/SC-08; conflict/claim",
    "PRV-008": "SC-04; evidence not truth; availability",
    "PRV-010": "SC-04/SC-07; accepted fact requires decision; bitemporal",
    "IDN-001": "SC-03; H01.2 tie; candidate/confirmed; T45",
    "IDN-002": "merge/split/unmerge/rename; concurrent; prototype",
    "PUB-001": "SC-18/SC-19/SC-24/SC-25; manifest digest; rollback",
    "PUB-002": "SC-18/SC-19/SC-25; one active; concurrent activation",
    "PUB-003": "SC-20; retract history; event idempotency",
    "CAR-008": "SC-15; P-21 stale snapshot/version pin",
    "CAR-009": "P-21/P-26/P-27/P-32; revoke/delete/digest; RLS smoke",
    "CLS-002": "SC-14; taxonomy version immutability",
    "GOV-004": "SC-16/SC-17; S19 five editors",
    "GOV-007": "SC-04/SC-16/SC-17; decision history; access revocation",
    "EXT-003": "SC-02/SC-27/SC-28; H12.1/H12.2",
}
DEFAULT_STAGE04_TEST = "Stage04 scenario suite; see stage04-test-plan.md"

CONCEPT_PROJECTION = []
for eid in ENTITIES:
    e = ENTITIES[eid]
    comp_def = CONCEPT_TO_COMPONENT[eid]
    comp = COMP_BY_ID[comp_def["logical_id"]]
    cls = JUST[eid]["classification"]
    ov = D.ENTITY_OVERRIDES.get(eid, {})
    rep_ru = ov.get("rep") or D.REPRESENTATION_RU.get(comp["representation_kind"], CLASS_DEFAULT_REP.get(cls, "специализированная структура"))
    # more precise representation by component/temporal kind for specific classes
    if eid == "PRV-006":
        rep_ru = "наблюдение"
    if eid == "ADM-019":
        rep_ru = "наблюдение"
    rationale = ov.get("rationale")
    if not rationale:
        rationale = f"{e['canonical_name']} сохраняется как {rep_ru} в {comp['logical_id']} ({comp['name']}); классификация Stage02: {cls} ({JUST[eid]['minimal_model_b_disposition']}). "
        if cls == "DERIVED":
            rationale += "Не источник истины; привязан к входам/версиям и пересобираем."
        elif cls in ("VALUE_OBJECT",):
            rationale += "Типизированное значение/справочник, а не самостоятельная предметная таблица по умолчанию."
        elif cls == "RELATIONSHIP":
            rationale += "Типизированная связь с периодом/ролью; не сводится к parent_id/атрибуту."
        elif cls == "ASSERTION":
            rationale += "Утверждение с областью/периодом/статусом и происхождением."
        elif cls == "EVENT":
            rationale += "Неизменяемое событие/история, не перезаписывающее прошлое."
        elif cls == "OPTIONAL_EXTENSION":
            rationale += "Опциональный контур, активируемый при подтверждённом сценарии."
        elif cls == "DEFERRED":
            rationale += "Отложен до подтверждения сценария; не входит в обязательное ядро."
        elif cls == "EXTERNAL":
            rationale += "Реестровая запись внешнего объекта; источник не равен истине."
    # transformation
    if eid in ("ORG-004", "PRG-001", "ADM-004", "ADM-005", "ADM-006", "ADM-021", "CUR-008", "EXT-002"):
        transformation = f"Нормализовать в типизированную запись ext.vocabulary_value (vocabulary_ref = {eid}); сохранить code/label/period/organization scope; concept-specific typed attributes по vocabulary_key; не смешивать с другими словарями."
    elif cls == "DERIVED":
        transformation = "Вычислять из канонических входов с версией правила/алгоритма; не мигрировать как источник истины; сохранять только как производный снимок/очередь при необходимости."
    elif cls == "RELATIONSHIP":
        transformation = "Разложить в типизированную связь/соглашение/участие с ролью, периодом, областью и происхождением; не сворачивать в parent_id/один FK."
    elif cls == "VALUE_OBJECT":
        transformation = "Хранить как типизированное значение/справочник/вложенный объект; не создавать универсальный ID без необходимости."
    elif cls == "ASSERTION":
        transformation = "Хранить как типизированное утверждение/наблюдение с валидным периодом, временем знания и основанием; конфликтующие значения сохранять."
    elif cls == "EVENT":
        transformation = "Хранить как неизменяемое событие/историю с временем и актором; не перезаписывать прошлые состояния."
    elif cls == "OPTIONAL_EXTENSION":
        transformation = "Выделить в опциональный компонент/расширение; активировать по сценарию; не делать владельцем академических фактов."
    elif cls == "DEFERRED":
        transformation = "Не инстанцировать в обязательном ядре; сохранить отложенный контракт до нового ADR/сценариев."
    elif cls == "EXTERNAL":
        transformation = "Зарегистрировать внешний источник/объект с метаданными и locator/доступностью; не считать доказательством истины."
    else:
        transformation = f"Сохранить в {comp['logical_id']} с внутренним opaque ID, областью/периодом/версией и типизированными ссылками; миграция из AS-IS по as-is-to-to-be.csv; не смешивать с соседними понятиями."
    # constraints
    constraint_ids = [i for i in comp["invariants"] if i in e["business_invariants"]] or e["business_invariants"]
    comp_c = comp["constraints"]
    required_constraints = "; ".join(constraint_ids[:8] + ([comp_c[0]] if comp_c else []) + ([comp_c[1]] if len(comp_c) > 1 and "UNIQUE" in comp_c[1] else []))
    if not required_constraints:
        required_constraints = "PK(id); NOT NULL mandatory; temporal/provenance/access policies"
    row = dict(
        conceptual_entity_id=eid,
        logical_component=comp["logical_id"],
        logical_representation=rep_ru,
        canonical_owner=comp["canonical_owner"],
        storage_responsibility=comp["storage_responsibility"],
        identity_strategy=e["identity_semantics"],
        lifecycle_strategy=f"{e['lifecycle']}; states: {', '.join(comp['lifecycle']['states'][:10])}; no destructive delete",
        required_constraints=required_constraints,
        transformation=transformation,
        rationale=rationale.strip(),
        required_stage04_test=STAGE04_TESTS.get(eid, DEFAULT_STAGE04_TEST),
    )
    CONCEPT_PROJECTION.append(row)

# ---------------------------------------------------------------------------
# CSV builders
# ---------------------------------------------------------------------------
def write_csv(path, rows, fieldnames):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return len(rows)

# conceptual-to-logical.csv
CTL_FIELDS = ["conceptual_entity_id", "logical_component", "logical_representation", "canonical_owner",
              "storage_responsibility", "identity_strategy", "lifecycle_strategy", "required_constraints",
              "transformation", "rationale", "required_stage04_test"]
write_csv(STAGE03 / "conceptual-to-logical.csv", CONCEPT_PROJECTION, CTL_FIELDS)

# logical-entities.csv
LE_FIELDS = ["logical_id", "module_id", "name", "representation_kind", "component_class", "canonical_owner",
             "conceptual_entities", "definition", "identity", "primary_key", "alternate_keys", "temporal_mode",
             "provenance_required", "provenance_level", "publication_policy", "access_classification",
             "rls_scope", "extension_policy", "lifecycle_states", "derived_dependencies",
             "invariants", "requirements", "evidence", "storage_responsibility", "notes"]
LE_ROWS = []
for c in COMPONENT_OBJS:
    LE_ROWS.append(dict(
        logical_id=c["logical_id"], module_id=c["module_id"], name=c["name"],
        representation_kind=c["representation_kind"], component_class=c["component_class"],
        canonical_owner=c["canonical_owner"], conceptual_entities=";".join(c["conceptual_entities"]),
        definition=c["definition"], identity=c["identity"],
        primary_key=";".join(c["keys"]["primary"]),
        alternate_keys=";".join("(" + ",".join(x) + ")" for x in c["keys"]["alternate"]),
        temporal_mode=c["temporal_policy"].get("mode"),
        provenance_required="true" if c["provenance_policy"].get("required") else "false",
        provenance_level=c["provenance_policy"].get("level"),
        publication_policy=c["publication_policy"],
        access_classification=c["access_policy"].get("classification"),
        rls_scope=c["access_policy"].get("rls_scope"),
        extension_policy=c["extension_policy"],
        lifecycle_states=";".join(c["lifecycle"]["states"]),
        derived_dependencies=";".join(c["derived_dependencies"]),
        invariants=";".join(c["invariants"]), requirements=";".join(c["requirements"]),
        evidence=";".join(c["evidence"]), storage_responsibility=c["storage_responsibility"],
        notes=c["notes"],
    ))
write_csv(STAGE03 / "logical-entities.csv", LE_ROWS, LE_FIELDS)

# logical-attributes.csv
LA_FIELDS = ["logical_id", "logical_attribute", "source_attribute_id", "source_entity_id", "definition",
             "conceptual_type", "logical_type", "cardinality", "mandatory", "nullability", "epistemic_states",
             "temporal_role", "constraints", "provenance_required", "is_key", "notes"]
write_csv(STAGE03 / "logical-attributes.csv", ATTR_ROWS, LA_FIELDS)

# logical-relationships.csv
LR_FIELDS = ["logical_relationship_id", "conceptual_relationship_id", "source_logical_id", "target_logical_id",
             "cardinality_source_to_target", "cardinality_target_to_source", "optionality", "mechanism",
             "keys", "semantics", "temporal_applicability", "allowed_states", "deletion_handling", "constraints", "notes"]
ALL_LRELS = LRELS + EXTRA_REL_OBJS
write_csv(STAGE03 / "logical-relationships.csv", ALL_LRELS, LR_FIELDS)

# component-matrix.csv
CM_FIELDS = ["module_id", "module_name", "responsibility", "canonical_data", "logical_components",
             "canonical_components_count", "derived_components_count", "control_components_count",
             "inputs", "outputs", "dependencies", "operations", "invariants", "transaction_boundaries",
             "allowed_states", "failure_boundaries", "contracts"]
CM_ROWS = []
for m in D.MODULES:
    comps = [c for c in COMPONENT_OBJS if c["module_id"] == m["module_id"]]
    canon = [c["logical_id"] for c in comps if c["component_class"] in ("canonical","assertion","observation","relationship","event","dictionary","optional")]
    derived = [c["logical_id"] for c in comps if c["component_class"] == "derived"]
    control = [c["logical_id"] for c in comps if c["component_class"] in ("operational","control")]
    CM_ROWS.append(dict(
        module_id=m["module_id"], module_name=m["name"], responsibility=m["responsibility"],
        canonical_data=m["canonical_data"],
        logical_components=";".join(c["logical_id"] for c in comps),
        canonical_components_count=len(canon), derived_components_count=len(derived),
        control_components_count=len(control), inputs=m["inputs"], outputs=m["outputs"],
        dependencies=m["dependencies"], operations=m["operations"], invariants=m["invariants"],
        transaction_boundaries=m["transaction_boundaries"], allowed_states=m["allowed_states"],
        failure_boundaries=m["failure_boundaries"], contracts=m["contracts"],
    ))
write_csv(STAGE03 / "component-matrix.csv", CM_ROWS, CM_FIELDS)

# invariant-enforcement.csv
IE_FIELDS = ["invariant_id", "name", "classification", "canonical_mechanism", "secondary_safety",
             "enforcement_level", "scope_limits", "bypass_paths", "verification_method",
             "negative_scenario", "stage04_required", "residual_status", "requirements",
             "logical_components", "contract_ids"]
IE_ROWS = []
for inv_id, inv in INVARIANTS.items():
    enc = D.INVARIANT_ENFORCEMENT.get(inv_id)
    if not enc:
        raise SystemExit(f"missing invariant enforcement for {inv_id}")
    level, canonical, secondary, limits, bypass, verify, negative, stage04, residual = enc
    # map invariants to components
    comps = [c["logical_id"] for c in COMPONENT_OBJS if inv_id in c["invariants"]]
    cls = "executable_reference" if (inv.get("executable") is True or str(inv.get("executable")).lower() == "true") else "conceptual_or_partial"
    IE_ROWS.append(dict(
        invariant_id=inv_id, name=inv["name"], classification=cls,
        canonical_mechanism=canonical, secondary_safety=secondary,
        enforcement_level=level, scope_limits=limits, bypass_paths=bypass,
        verification_method=verify, negative_scenario=negative,
        stage04_required=stage04, residual_status=residual,
        requirements=inv.get("source", ""),
        logical_components=";".join(comps),
        contract_ids=";".join(contract_contracts_for_invariant(inv_id)) if False else "",
    ))
# contract mapping manually
INV_CONTRACTS = {
 "INV-ADM-001": ["seat-aggregation", "fact-acceptance"],
 "INV-ADM-002": ["seat-aggregation"],
 "INV-ADM-003": ["requirement-evaluation"],
 "INV-ADM-004": ["requirement-evaluation", "fact-acceptance"],
 "INV-ADM-005": ["fact-acceptance", "temporal-query"],
 "INV-ADM-006": ["seat-aggregation"],
 "INV-ADM-007": ["seat-aggregation", "fact-acceptance"],
 "INV-ORG-003": ["publication", "editorial-change"],
 "INV-ORG-004": ["fact-acceptance", "publication"],
 "INV-PRG-005": ["identity-resolution", "temporal-query"],
 "INV-CUR-001": ["ingestion", "fact-acceptance"],
 "INV-CUR-002": ["temporal-query", "publication"],
 "INV-CLS-001": ["fact-acceptance", "editorial-change"],
 "INV-CLS-002": ["extension-registration", "publication"],
 "INV-CLS-003": ["fact-acceptance", "temporal-query"],
 "INV-PRV-001": ["fact-acceptance"],
 "INV-PRV-002": ["ingestion"],
 "INV-PRV-003": ["ingestion", "fact-acceptance"],
 "INV-PRV-004": ["fact-acceptance", "editorial-change"],
 "INV-PRV-006": ["fact-acceptance"],
 "INV-TMP-001": ["temporal-query"],
 "INV-TMP-002": ["temporal-query", "publication"],
 "INV-TMP-003": ["temporal-query"],
 "INV-IDN-001": ["identity-resolution"],
 "INV-IDN-002": ["identity-resolution"],
 "INV-IDN-003": ["identity-resolution", "ingestion"],
 "INV-GOV-001": ["editorial-change", "publication"],
 "INV-GOV-002": ["access-revocation"],
 "INV-PUB-001": ["publication", "recovery"],
 "INV-PUB-002": ["publication", "recovery"],
 "INV-EXT-001": ["extension-registration"],
 "INV-EXT-002": ["extension-registration"],
 "INV-REF-001": ["fact-acceptance", "publication"],
 "INV-UNC-001": ["seat-aggregation", "fact-acceptance"],
 "INV-UNC-002": ["seat-aggregation", "projection-rebuild"],
 "INV-CAR-001": ["semantic-search", "publication"],
 "INV-CAR-002": ["access-revocation", "recovery"],
 "INV-CAR-003": ["publication"],
}
for row in IE_ROWS:
    row["contract_ids"] = ";".join(INV_CONTRACTS.get(row["invariant_id"], []))
write_csv(STAGE03 / "invariant-enforcement.csv", IE_ROWS, IE_FIELDS)

# requirements-traceability.csv
REQ_CONTRACTS = {
 "REQ-ADM-06": "seat-aggregation", "REQ-ADM-07": "seat-aggregation", "REQ-ADM-04": "requirement-evaluation",
 "REQ-ADM-05": "requirement-evaluation", "REQ-ADM-08": "fact-acceptance; temporal-query",
 "REQ-ADM-09": "fact-acceptance; temporal-query", "REQ-PRV-01": "ingestion; fact-acceptance",
 "REQ-PRV-02": "ingestion; fact-acceptance", "REQ-PRV-03": "fact-acceptance; editorial-change",
 "REQ-PRV-04": "ingestion; fact-acceptance", "REQ-PRV-05": "fact-acceptance; publication",
 "REQ-PRV-06": "fact-acceptance", "REQ-IDN-01": "identity-resolution", "REQ-IDN-02": "identity-resolution; temporal-query",
 "REQ-IDN-03": "identity-resolution", "REQ-TMP-01": "temporal-query", "REQ-TMP-02": "temporal-query; publication",
 "REQ-TMP-03": "temporal-query", "REQ-GOV-01": "access-revocation", "REQ-GOV-02": "editorial-change; publication",
 "REQ-GOV-03": "editorial-change; fact-acceptance", "REQ-GOV-04": "access-revocation; recovery",
 "REQ-PUB-01": "publication", "REQ-PUB-02": "publication; recovery", "REQ-PUB-03": "publication",
 "REQ-EXT-01": "extension-registration", "REQ-EXT-02": "extension-registration", "REQ-EXT-03": "extension-registration",
 "REQ-CAR-01": "projection-rebuild", "REQ-CAR-02": "projection-rebuild", "REQ-CAR-03": "projection-rebuild; publication",
 "REQ-CAR-04": "access-revocation; recovery", "REQ-CAR-05": "publication",
 "REQ-CLS-01": "typology? publication", "REQ-CLS-02": "editorial-change; fact-acceptance", "REQ-CLS-03": "projection-rebuild; fact-acceptance",
 "REQ-SCOPE-01": "publication", "REQ-SCOPE-02": "publication", "REQ-CONS-01": "fact-acceptance; publication",
 "REQ-A-01": "ingestion; publication", "REQ-A-02": "editorial-change; publication",
}
REQ_PARTIAL = {"REQ-ORG-05", "REQ-PRG-04", "REQ-PRV-03", "REQ-PRV-06", "REQ-CAR-04", "REQ-CAR-05", "REQ-GOV-04", "REQ-ADM-05", "REQ-CLS-02", "REQ-CLS-03", "REQ-C-01", "REQ-A-01", "REQ-A-02"}
REQ_ROWS = []
for r in MODEL["requirements"]:
    rid = r["id"]
    comps = [c["logical_id"] for c in COMPONENT_OBJS if rid in c["requirements"] or rid == "REQ-C-01" and "gov.analytics_event" in c["logical_id"]]
    # dedupe/sort
    comps = list(dict.fromkeys(comps))
    status = "DEFERRED_OPTIONAL" if rid == "REQ-C-01" else ("PARTIAL_OPEN_DEPENDENCY" if rid in REQ_PARTIAL else "ADDRESSED_BY_LOGICAL_ARCHITECTURE")
    REQ_ROWS.append(dict(
        requirement_id=rid, title=r["title"], category=r["category_label"], domain=r["domain"],
        priority=r["priority"], description=r["description"],
        logical_components=";".join(comps),
        invariants=";".join(r["invariants"]),
        contracts=REQ_CONTRACTS.get(rid, "editorial-change; publication" if r["category"] != "perspective" else ""),
        mechanisms="типизированные логические компоненты + ограничения/контракты; см. logical-model.json и invariant-enforcement.csv",
        stage04_validation="Stage04 test plan / corresponding scenario; not executed here",
        status=status, notes=r.get("source", ""),
    ))
write_csv(STAGE03 / "requirements-traceability.csv", REQ_ROWS,
          ["requirement_id", "title", "category", "domain", "priority", "description", "logical_components",
           "invariants", "contracts", "mechanisms", "stage04_validation", "status", "notes"])

# problem-traceability.csv
PROB_REG = {}
with open(REPO / "db-v2" / "stage-01" / "problem-register.csv", encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        PROB_REG[row["problem_id"]] = row
PROB_STAGE02 = {}
with open(STAGE02 / "problem-traceability.csv", encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        PROB_STAGE02[row["problem_id"]] = row
PROB_FIELDS = ["problem_id", "title", "classification", "severity", "actual_impact", "affected_requirements",
               "architectural_mechanism", "logical_components", "expected_outcome", "verification_method",
               "product_change_required", "remaining_limitations", "closure_stage", "status", "evidence"]
PROB_ROWS = []
for pid, reg in PROB_REG.items():
    s2 = PROB_STAGE02.get(pid, {})
    ov = D.PROBLEM_OVERRIDES.get(pid, {})
    mech = ov.get("mechanism", s2.get("stage_action", "см. Stage02"))
    comps = ov.get("components", "")
    if not comps:
        # derive from model_parts concept ids
        parts = [x for x in s2.get("model_parts", "").split(";") if x in ENTITIES]
        comps = ";".join(dict.fromkeys(component_for(x) for x in parts))
    if not comps:
        comps = "MOD-ACCESS; MOD-PUBLICATION; contract registry" if pid in ("P-14","P-19","P-28","P-31") else "см. Stage02/architecture"
    status = "ADDRESSED_BY_DESIGN" if ov else ("NOT_APPLICABLE" if s2.get("resolution_type","").startswith(("NOT_APPLICABLE","PRODUCT")) else "PARTIAL")
    if pid in ("P-03", "P-13", "P-15", "P-19", "P-25", "P-29", "P-30", "P-31", "P-33"):
        status = "EXTERNAL_OR_OPEN"
    residual = s2.get("residual_risk", "")
    PROB_ROWS.append(dict(
        problem_id=pid, title=reg.get("title", s2.get("title", "")),
        classification=reg.get("classification", ""), severity=reg.get("severity", ""),
        actual_impact=reg.get("actual_impact", ""),
        affected_requirements=s2.get("requirement_ids", ""),
        architectural_mechanism=mech, logical_components=comps,
        expected_outcome=ov.get("expected", "см. механизм/требования"),
        verification_method=ov.get("verification", "Stage04 проверки; не объявлять закрытой только по проекту"),
        product_change_required=ov.get("product_change", "см. Stage05/06"),
        remaining_limitations=residual, closure_stage=ov.get("closure", "Stage 04/05/06"),
        status=status, evidence=reg.get("evidence", "")[:1200],
    ))
write_csv(STAGE03 / "problem-traceability.csv", PROB_ROWS, PROB_FIELDS)

# hypothesis-adoption.csv
HYPS = []
with open(REPO / "stage-07" / "current.csv", encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f, delimiter=";"):
        HYPS.append(row)
if len(HYPS) != 48:
    raise SystemExit(f"expected 48 hypotheses, got {len(HYPS)}")
# stage02 mapping
H_MAP = {}
with open(STAGE02 / "research-hypotheses-mapping.csv", encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        H_MAP[row["mapping_id"]] = row
# requirement lookup by entity/invariant
req_by_entity = defaultdict(set)
req_by_inv = defaultdict(set)
for r in MODEL["requirements"]:
    for e in r["entities"]: req_by_entity[e].add(r["id"])
    for i in r["invariants"]: req_by_inv[i].add(r["id"])
H_FIELDS = ["hypothesis_id", "class_code", "title", "research_status", "research_evidence", "limitations",
            "applicability_to_andromeda", "affected_requirements", "proposed_mechanism",
            "architecture_decision", "adoption_status", "required_stage04_validation", "residual_risk"]
H_ROWS = []
for h in HYPS:
    hid = h["Гипотеза"]
    dec = D.HYPOTHESIS_DECISIONS.get(hid)
    if not dec:
        raise SystemExit(f"missing hypothesis decision {hid}")
    m = H_MAP.get(hid, {})
    ents = [x for x in m.get("model_entities", "").split(";") if x in ENTITIES]
    invs = [x for x in m.get("invariant_ids", "").split(";") if x in INVARIANTS]
    reqs = set()
    for e in ents: reqs |= req_by_entity.get(e, set())
    for i in invs: reqs |= req_by_inv.get(i, set())
    if not reqs:
        reqs = {"REQ-SCOPE-01"}
    evidence = f"{h['Стенд и ревизия']}; {h['Доказательство']}"
    H_ROWS.append(dict(
        hypothesis_id=hid, class_code=h["Класс"], title=h["Название"],
        research_status=h["Статус"], research_evidence=evidence,
        limitations=h["Результат"],
        applicability_to_andromeda=m.get("applicability_to_model", "direct") + "; " + m.get("current_system_status", ""),
        affected_requirements=";".join(sorted(reqs)),
        proposed_mechanism=dec["mechanism"], architecture_decision=dec["decision"],
        adoption_status=dec["adoption"], required_stage04_validation=dec["stage04"],
        residual_risk=dec["risk"],
    ))
write_csv(STAGE03 / "hypothesis-adoption.csv", H_ROWS, H_FIELDS)

# compatibility-matrix.csv
COMP_FIELDS = ["contract_id", "existing_contract", "surface", "canonical_data_needed", "logical_components",
               "transformations", "preserved_unchanged", "requires_change", "incompatible_or_corrected_semantics",
               "data_to_migrate", "non_automatic_recovery", "stage04_test"]
write_csv(STAGE03 / "compatibility-matrix.csv", D.COMPATIBILITY, COMP_FIELDS)

# open-obligations.csv
OB_FIELDS = ["obligation_id", "topic", "current_status", "required_evidence", "responsible_component",
             "target_stage", "blocks_design", "blocks_physical", "blocks_production", "notes"]
write_csv(STAGE03 / "open-obligations.csv", D.OPEN_OBLIGATIONS, OB_FIELDS)

# stage04-scenarios.csv
SC_FIELDS = ["scenario_id", "requirement_id", "title", "involved_components", "initial_state", "operation",
             "expected_state", "expected_result", "forbidden_result", "verification_method",
             "actual_result", "status", "evidence"]
SC_ROWS = []
for s in D.SCENARIOS:
    sc = dict(s)
    if "ANALYTICAL" in s["verification"] and "PROTOTYPE" in s["verification"]:
        sc["verification_level"] = "ANALYTICAL+PROTOTYPE_SMOKE"
    elif "PROTOTYPE" in s["verification"]:
        sc["verification_level"] = "PROTOTYPE_SMOKE"
    else:
        sc["verification_level"] = "ANALYTICAL_ONLY"
    sc["involved_components"] = s["components"]
    sc["initial_state"] = s["initial"]
    sc["forbidden_result"] = s["forbidden"]
    sc["verification_method"] = s["verification"]
    sc["actual_result"] = s["actual"]
    sc["evidence"] = s.get("evidence", "")
    SC_ROWS.append(sc)
write_csv(STAGE03 / "stage04-scenarios.csv", SC_ROWS, SC_FIELDS + ["verification_level"])

# ---------------------------------------------------------------------------
# logical-model.json
# ---------------------------------------------------------------------------
MODEL_COUNTS = dict(
    modules=len(D.MODULES),
    logical_components=len(COMPONENT_OBJS),
    conceptual_entities=len(ENTITIES),
    conceptual_attributes=len(ATTRIBUTES),
    conceptual_relationships=len(RELATIONSHIPS),
    logical_relationships=len(ALL_LRELS),
    invariants=len(INVARIANTS),
    requirements=len(REQUIREMENTS),
    evidence=len(MODEL["evidence"]),
    lifecycles=len(LIFECYCLES),
)
# component class counts
CLASS_COUNTS = defaultdict(int)
for c in COMPONENT_OBJS:
    CLASS_COUNTS[c["component_class"]] += 1

LOGICAL_MODEL = dict(
    logical_model_id="andromeda-logical-model",
    logical_model_version="1.1.0-stage03.1",
    stage="03",
    status="validated",
    generated_at=GENERATED_AT,
    baselines=dict(
        research_repository="artemnoor/andromeda-db-research",
        research_main_commit="7b8a6a3481c65674d7944c58c981c9bf53bad5ea",
        stage02_commit="57d023dcbe33d27999d93624cdde00a0b5060d3e",
        product_repository="artemnoor/andromeda",
        product_commit="70d780f3d0c59f3ca2b6b8428136d039af93cfd7",
        product_tag="v1.0.1",
        schema_revision="d1f4c7a92b60",
    ),
    representation_kinds=D.REPRESENTATION_KINDS,
    modules=D.MODULES,
    components=COMPONENT_OBJS,
    logical_relationships=ALL_LRELS,
    conceptual_projection=[{k: r[k] for k in ("conceptual_entity_id","logical_component","logical_representation","canonical_owner")} for r in CONCEPT_PROJECTION],
    contracts=D.CONTRACT_IDS,
    counts=dict(MODEL_COUNTS, component_classes=dict(CLASS_COUNTS)),
)
(STAGE03 / "logical-model.json").write_text(json.dumps(LOGICAL_MODEL, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

# schema (Draft 2020-12)
def obj_schema(props, required=None, additional=False):
    return {"type": "object", "properties": props, "required": required or list(props.keys()), "additionalProperties": additional}

LOGICAL_MODEL_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://andromeda-db-research.local/db-v2/stage-03/logical-model.schema.json",
    "title": "Andromeda DB 2.0 Stage 03 logical model",
    "type": "object",
    "additionalProperties": False,
    "required": ["logical_model_id", "logical_model_version", "stage", "status", "generated_at", "baselines",
                 "representation_kinds", "modules", "components", "logical_relationships",
                 "conceptual_projection", "contracts", "counts"],
    "properties": {
        "logical_model_id": {"const": "andromeda-logical-model"},
        "logical_model_version": {"type": "string", "minLength": 1},
        "stage": {"const": "03"},
        "status": {"type": "string", "minLength": 1},
        "generated_at": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
        "baselines": {"type": "object"},
        "representation_kinds": {"type": "array", "minItems": 1, "uniqueItems": True,
                                 "items": {"type": "string", "enum": D.REPRESENTATION_KINDS}},
        "contracts": {"type": "array", "minItems": 13, "uniqueItems": True, "items": {"type": "string"}},
        "modules": {
            "type": "array", "minItems": 1,
            "items": {
                "type": "object",
                "required": ["module_id", "name", "responsibility", "canonical_data", "inputs", "outputs",
                             "dependencies", "operations", "invariants", "transaction_boundaries",
                             "allowed_states", "failure_boundaries", "contracts"],
                "properties": {
                    "module_id": {"type": "string", "pattern": r"^MOD-[A-Z0-9-]+$"},
                    "name": {"type": "string", "minLength": 1},
                    "responsibility": {"type": "string", "minLength": 1},
                    "canonical_data": {"type": "string"},
                    "inputs": {"type": "string"},
                    "outputs": {"type": "string"},
                    "dependencies": {"type": "string"},
                    "operations": {"type": "string"},
                    "invariants": {"type": "string"},
                    "transaction_boundaries": {"type": "string"},
                    "allowed_states": {"type": "string"},
                    "failure_boundaries": {"type": "string"},
                    "contracts": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
        "components": {
            "type": "array", "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["logical_id", "module_id", "name", "definition", "representation_kind",
                             "canonical_owner", "conceptual_entities", "logical_attributes", "identity",
                             "keys", "relationships", "constraints", "temporal_policy", "provenance_policy",
                             "publication_policy", "access_policy", "extension_policy", "lifecycle",
                             "derived_dependencies", "invariants", "requirements", "evidence"],
                "properties": {
                    "logical_id": {"type": "string", "pattern": r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$"},
                    "module_id": {"type": "string", "pattern": r"^MOD-[A-Z0-9-]+$"},
                    "name": {"type": "string", "minLength": 1},
                    "definition": {"type": "string", "minLength": 1},
                    "representation_kind": {"type": "string", "enum": D.REPRESENTATION_KINDS},
                    "component_class": {"type": "string", "enum": ["canonical","assertion","observation","relationship","event","dictionary","optional","derived","operational","control","deferred"]},
                    "canonical_owner": {"type": "string", "minLength": 1},
                    "conceptual_entities": {"type": "array", "items": {"type": "string", "pattern": r"^[A-Z]+-[0-9]{3}$"}},
                    "logical_attributes": {
                        "type": "array", "minItems": 1,
                        "items": {
                            "type": "object",
                            "required": ["name", "logical_type", "cardinality", "mandatory"],
                            "properties": {
                                "name": {"type": "string", "pattern": r"^[a-z_][a-z0-9_.]*$"},
                                "logical_type": {"type": "string", "minLength": 1},
                                "cardinality": {"type": "string", "pattern": r"^([0-9]|0\.\.1|1|0\.\.\*|1\.\.\*|[2-9]\.\.\*|[2-9]\.\.[2-9])$"},
                                "mandatory": {"type": "boolean"},
                                "nullability": {"type": "string"},
                                "definition": {"type": "string"},
                                "conceptual_type": {"type": "string"},
                                "source_attribute_ids": {"type": "array", "items": {"type": "string"}},
                                "source_entity_ids": {"type": "array", "items": {"type": "string"}},
                                "epistemic_states": {"type": "string"},
                                "temporal_role": {"type": "string"},
                                "constraints": {"type": "string"},
                                "provenance_required": {"type": "boolean"},
                                "notes": {"type": "string"},
                                "is_key": {"type": "boolean"},
                            },
                            "additionalProperties": False,
                        },
                    },
                    "identity": {"type": "string", "minLength": 1},
                    "keys": {
                        "type": "object",
                        "required": ["primary", "alternate"],
                        "properties": {
                            "primary": {"type": "array", "items": {"type": "string"}},
                            "alternate": {"type": "array", "items": {"type": "array", "minItems": 1, "items": {"type": "string"}}},
                        },
                        "additionalProperties": False,
                    },
                    "relationships": {"type": "array", "items": {"type": "string"}},
                    "constraints": {"type": "array", "minItems": 1, "items": {"type": "string", "minLength": 1}},
                    "temporal_policy": {
                        "type": "object",
                        "required": ["mode", "requires_history", "valid_time", "knowledge_time", "correction_policy", "deletion_policy", "time_precision"],
                        "properties": {
                            "mode": {"type": "string", "minLength": 1},
                            "requires_history": {"type": "boolean"},
                            "valid_time": {},
                            "knowledge_time": {},
                            "separate_publication_history": {},
                            "time_precision": {"type": "string"},
                            "correction_policy": {"type": "string", "minLength": 1},
                            "deletion_policy": {"type": "string", "minLength": 1},
                            "notes": {"type": "string"},
                        },
                        "additionalProperties": False,
                    },
                    "provenance_policy": {
                        "type": "object",
                        "required": ["required", "level", "evidence_required_for_acceptance"],
                        "properties": {
                            "required": {"type": "boolean"},
                            "level": {"type": "string", "minLength": 1},
                            "evidence_required_for_acceptance": {"type": "boolean"},
                            "basis_fields": {"type": "array", "items": {"type": "string"}},
                            "notes": {"type": "string"},
                        },
                        "additionalProperties": False,
                    },
                    "publication_policy": {"type": "string", "enum": ["canonical_release","optional_release","derived_not_canonical","internal_workflow","restricted_evidence","personal_minimized","operational_not_published","analytics_not_release","deferred_not_published"]},
                    "access_policy": {
                        "type": "object",
                        "required": ["classification", "rls_scope", "read_roles", "write_roles"],
                        "properties": {
                            "classification": {"type": "string", "minLength": 1},
                            "rls_scope": {"type": "string", "minLength": 1},
                            "read_roles": {"type": "array", "items": {"type": "string"}},
                            "write_roles": {"type": "array", "items": {"type": "string"}},
                            "notes": {"type": "string"},
                        },
                        "additionalProperties": False,
                    },
                    "extension_policy": {"type": "string", "enum": ["closed_core","vocabulary_extensible","typed_extension_allowed","optional_extension","deferred","derived_projection"]},
                    "lifecycle": {
                        "type": "object",
                        "required": ["states", "transitions_policy"],
                        "properties": {
                            "states": {"type": "array", "minItems": 1, "items": {"type": "string"}},
                            "lifecycle_refs": {"type": "array", "items": {"type": "string"}},
                            "transitions_policy": {"type": "string", "minLength": 1},
                        },
                        "additionalProperties": False,
                    },
                    "derived_dependencies": {"type": "array", "items": {"type": "string", "pattern": r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$"}},
                    "invariants": {"type": "array", "uniqueItems": True, "items": {"type": "string", "pattern": r"^INV-[A-Z]+-[0-9]{3}$"}},
                    "requirements": {"type": "array", "uniqueItems": True, "items": {"type": "string", "pattern": r"^REQ-[A-Z0-9-]+$"}},
                    "evidence": {"type": "array", "uniqueItems": True, "items": {"type": "string", "pattern": r"^EV-[0-9]{3}$"}},
                    "storage_responsibility": {"type": "string", "minLength": 1},
                    "notes": {"type": "string"},
                },
            },
        },
        "logical_relationships": {
            "type": "array", "minItems": 190,
            "items": {
                "type": "object",
                "required": ["logical_relationship_id", "source_logical_id", "target_logical_id",
                             "cardinality_source_to_target", "cardinality_target_to_source", "optionality",
                             "keys", "semantics", "temporal_applicability", "allowed_states",
                             "deletion_handling", "constraints"],
                "properties": {
                    "logical_relationship_id": {"type": "string", "pattern": r"^LREL(-[0-9]{3}|-X[0-9]{2})$"},
                    "conceptual_relationship_id": {"type": ["string", "null"]},
                    "source_logical_id": {"type": "string", "minLength": 1},
                    "target_logical_id": {"type": "string", "minLength": 1},
                    "cardinality_source_to_target": {"type": "string", "pattern": r"^([0-9]|0\.\.1|1|0\.\.\*|1\.\.\*|[2-9]\.\.\*|[2-9]\.\.[2-9])$"},
                    "cardinality_target_to_source": {"type": "string", "pattern": r"^([0-9]|0\.\.1|1|0\.\.\*|1\.\.\*|[2-9]\.\.\*|[2-9]\.\.[2-9])$"},
                    "optionality": {"type": "string", "enum": ["mandatory", "optional"]},
                    "mechanism": {"type": "string", "minLength": 1},
                    "keys": {"type": "string", "minLength": 1},
                    "semantics": {"type": "string", "minLength": 1},
                    "temporal_applicability": {"type": "string", "minLength": 1},
                    "allowed_states": {"type": "string", "minLength": 1},
                    "deletion_handling": {"type": "string", "minLength": 1},
                    "constraints": {"type": "string", "minLength": 1},
                    "notes": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
        "conceptual_projection": {
            "type": "array", "minItems": 96, "maxItems": 96,
            "items": {
                "type": "object",
                "required": ["conceptual_entity_id", "logical_component", "logical_representation", "canonical_owner"],
                "properties": {
                    "conceptual_entity_id": {"type": "string", "pattern": r"^[A-Z]+-[0-9]{3}$"},
                    "logical_component": {"type": "string", "minLength": 1},
                    "logical_representation": {"type": "string", "minLength": 1},
                    "canonical_owner": {"type": "string", "minLength": 1},
                },
                "additionalProperties": False,
            },
        },
        "counts": {"type": "object", "required": ["modules", "logical_components", "conceptual_entities",
                                                    "conceptual_attributes", "conceptual_relationships",
                                                    "logical_relationships", "invariants", "requirements", "evidence", "lifecycles"]},
    },
}
(STAGE03 / "logical-model.schema.json").write_text(json.dumps(LOGICAL_MODEL_SCHEMA, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

# ---------------------------------------------------------------------------
# Mermaid diagrams (generate safe, validated syntax)
# ---------------------------------------------------------------------------
def mmd_id(s):
    return re.sub(r"[^A-Za-z0-9_]", "_", s)

# architecture.mmd module-level
lines = ["flowchart LR", "  classDef core fill:#e8f1ff,stroke:#1f4e79,color:#111;", "  classDef aux fill:#fff5e6,stroke:#8a5a00,color:#111;", "  classDef derived fill:#eef7ee,stroke:#2f6b2f,color:#111;", "  classDef control fill:#f2eef7,stroke:#5b3f7a,color:#111;"]
module_kind = {
 "MOD-ACADEMIC-CORE":"core","MOD-ADMISSION":"core","MOD-CURRICULUM":"core","MOD-PROVENANCE":"core",
 "MOD-IDENTITY":"core","MOD-TEMPORAL":"core","MOD-PUBLICATION":"core","MOD-EXTENSIONS":"core",
 "MOD-CLASSIFICATION":"aux","MOD-EDITORIAL":"control","MOD-INGESTION":"control","MOD-ACCESS":"control",
 "MOD-RECOMMENDATION":"aux","MOD-SAVED-RESULTS":"aux","MOD-SEARCH":"derived","MOD-ANALYTICS":"derived",
}
for m in D.MODULES:
    mid = mmd_id(m["module_id"])
    label = m["name"].replace('"', "'")
    lines.append(f'  {mid}["{label}"]:::{module_kind.get(m["module_id"],"core")}')
# edges from module dependency text keywords
dep_edges = [
 ("MOD-ACADEMIC-CORE","MOD-EXTENSIONS"),("MOD-ACADEMIC-CORE","MOD-PROVENANCE"),
 ("MOD-ADMISSION","MOD-ACADEMIC-CORE"),("MOD-ADMISSION","MOD-PROVENANCE"),("MOD-ADMISSION","MOD-EXTENSIONS"),
 ("MOD-CURRICULUM","MOD-ACADEMIC-CORE"),("MOD-CURRICULUM","MOD-PROVENANCE"),("MOD-CURRICULUM","MOD-EXTENSIONS"),
 ("MOD-CLASSIFICATION","MOD-CURRICULUM"),("MOD-CLASSIFICATION","MOD-PROVENANCE"),
 ("MOD-IDENTITY","MOD-ACADEMIC-CORE"),("MOD-IDENTITY","MOD-PROVENANCE"),
 ("MOD-INGESTION","MOD-PROVENANCE"),("MOD-INGESTION","MOD-IDENTITY"),("MOD-INGESTION","MOD-EXTENSIONS"),
 ("MOD-EDITORIAL","MOD-PROVENANCE"),("MOD-EDITORIAL","MOD-ACCESS"),
 ("MOD-PUBLICATION","MOD-PROVENANCE"),("MOD-PUBLICATION","MOD-EDITORIAL"),("MOD-PUBLICATION","MOD-ACCESS"),
 ("MOD-RECOMMENDATION","MOD-PUBLICATION"),("MOD-RECOMMENDATION","MOD-CLASSIFICATION"),
 ("MOD-SAVED-RESULTS","MOD-RECOMMENDATION"),("MOD-SAVED-RESULTS","MOD-PUBLICATION"),("MOD-SAVED-RESULTS","MOD-ACCESS"),
 ("MOD-SEARCH","MOD-PUBLICATION"),("MOD-SEARCH","MOD-ACCESS"),
 ("MOD-ANALYTICS","MOD-PUBLICATION"),("MOD-ANALYTICS","MOD-ACCESS"),
 ("MOD-ACCESS","MOD-EXTENSIONS"),
]
for a,b in dep_edges:
    lines.append(f"  {mmd_id(a)} --> {mmd_id(b)}")
lines += [
 '  PRODUCT["Andromeda v1.0.1 product contracts (Stage06 compatibility views)"]:::aux',
 '  PROTOTYPES["Stage03 isolated PostgreSQL prototypes (smoke only)"]:::control',
 '  PRODUCT --> MOD_PUBLICATION',
 '  PROTOTYPES -. verifies .-> MOD_TEMPORAL',
 '  PROTOTYPES -. verifies .-> MOD_PUBLICATION',
 '  PROTOTYPES -. verifies .-> MOD_ACCESS',
]
(STAGE03 / "architecture.mmd").write_text("\n".join(lines) + "\n", encoding="utf-8")

# logical-data-model.mmd ER diagram core selected
er_lines = ["erDiagram"]
def er_ent(name, fields):
    er_lines.append(f"  {name} {{")
    for typ, fname in fields:
        er_lines.append(f"    {typ} {fname}")
    er_lines.append("  }")
er_ent("CORE_ORGANIZATION", [("uuid","id"),("text","official_name"),("text","organization_kind"),("text","status")])
er_ent("CORE_ORG_UNIT", [("uuid","id"),("uuid","organization_ref"),("uuid","unit_type_ref"),("text","branch_status")])
er_ent("CORE_ORG_RELATION", [("uuid","id"),("text","relation_kind"),("uuid","source_ref"),("uuid","target_ref"),("date","valid_from"),("date","valid_to")])
er_ent("PRG_PROGRAM", [("uuid","id"),("uuid","direction_ref"),("text","name"),("text","status")])
er_ent("PRG_IMPLEMENTATION", [("uuid","id"),("uuid","program_ref"),("text","study_form"),("text","language")])
er_ent("ADM_CAMPAIGN", [("uuid","id"),("uuid","organization_ref"),("int","year"),("text","status")])
er_ent("ADM_OFFERING", [("uuid","id"),("uuid","campaign_ref"),("uuid","implementation_ref"),("uuid","direction_ref")])
er_ent("ADM_COMPETITION_POOL", [("uuid","id"),("uuid","campaign_ref"),("text","scope_level"),("uuid","funding_type_ref")])
er_ent("ADM_SEAT_ALLOCATION", [("uuid","id"),("text","seat_semantics"),("text","quantity_status"),("int","quantity"),("uuid","campaign_ref"),("date","valid_from"),("date","valid_to")])
er_ent("ADM_ALLOCATION_RELATION", [("uuid","id"),("uuid","allocation_a_ref"),("uuid","allocation_b_ref"),("text","overlap_kind")])
er_ent("ADM_SEAT_AGGREGATE", [("uuid","id"),("text","query_kind"),("text","aggregation_status"),("text","completeness"),("text","rule_version")])
er_ent("ADM_OFFERING_POOL_PARTICIPATION", [("uuid","id"),("uuid","pool_ref"),("uuid","offering_ref"),("text","relation_type")])
er_ent("CUR_CURRICULUM_REVISION", [("uuid","id"),("uuid","plan_ref"),("text","version_label"),("text","status")])
er_ent("CUR_PLAN_COMPONENT", [("uuid","id"),("uuid","plan_edition_ref"),("uuid","discipline_ref"),("int","semester"),("text","identity_status")])
er_ent("PRV_SOURCE_ARTIFACT", [("uuid","id"),("text","sha256"),("text","storage_status"),("timestamptz","fetched_at")])
er_ent("PRV_OBSERVATION", [("uuid","id"),("uuid","artifact_ref"),("text","extraction_status"),("timestamptz","observed_at"),("timestamptz","recorded_at")])
er_ent("PRV_CLAIM", [("uuid","id"),("uuid","observation_ref"),("uuid","subject_ref"),("text","predicate"),("text","claim_status")])
er_ent("PRV_ACCEPTED_FACT", [("uuid","id"),("uuid","subject_ref"),("uuid","decision_ref"),("text","status"),("uuid","release_ref")])
er_ent("IDN_IDENTITY_MATCH", [("uuid","id"),("uuid","target_ref"),("uuid","candidate_ref"),("text","match_status"),("uuid","decision_ref")])
er_ent("IDN_IDENTITY_CHANGE", [("uuid","id"),("text","change_kind"),("text","status"),("uuid","decision_ref")])
er_ent("GOV_EDITORIAL_PROPOSAL", [("uuid","id"),("text","proposal_type"),("text","status"),("int","version")])
er_ent("GOV_EDITORIAL_DECISION", [("uuid","id"),("text","decision_kind"),("uuid","actor_ref"),("timestamptz","decided_at")])
er_ent("PUB_RELEASE", [("uuid","id"),("text","release_key"),("text","manifest_digest"),("text","status")])
er_ent("PUB_RELEASE_MANIFEST_ENTRY", [("uuid","id"),("uuid","release_ref"),("text","component_id"),("text","row_version_ref"),("text","content_digest")])
er_ent("PUB_RELEASE_ACTIVATION", [("uuid","id"),("uuid","release_ref"),("text","channel"),("text","status"),("timestamptz","activated_at")])
er_ent("PUB_PUBLICATION_EVENT", [("uuid","id"),("uuid","release_ref"),("text","channel"),("text","status"),("timestamptz","published_at")])
er_ent("CAR_SAVED_RESULT", [("uuid","id"),("text","token_hash"),("text","payload_digest"),("uuid","release_ref"),("text","status")])
er_rels = [
 ("CORE_ORGANIZATION","||--o{","CORE_ORG_UNIT","has_unit"),
 ("CORE_ORGANIZATION","||--o{","CORE_ORG_RELATION","from_relation"),
 ("CORE_ORG_UNIT","||--o{","CORE_ORG_RELATION","to_relation"),
 ("PRG_PROGRAM","||--o{","PRG_IMPLEMENTATION","implementation_of"),
 ("ADM_CAMPAIGN","||--o{","ADM_OFFERING","offering_in_campaign"),
 ("PRG_IMPLEMENTATION","||--o{","ADM_OFFERING","offering_for_implementation"),
 ("ADM_CAMPAIGN","||--o{","ADM_COMPETITION_POOL","pool_in_campaign"),
 ("ADM_OFFERING","}o--o{","ADM_COMPETITION_POOL","participation_no_seats"),
 ("ADM_COMPETITION_POOL","||--o{","ADM_SEAT_ALLOCATION","allocation_for_pool"),
 ("ADM_SEAT_ALLOCATION","}o--o{","ADM_ALLOCATION_RELATION","overlap_relation"),
 ("ADM_SEAT_ALLOCATION","}o--o{","ADM_SEAT_AGGREGATE","aggregation_includes"),
 ("CUR_CURRICULUM_REVISION","||--o{","CUR_PLAN_COMPONENT","item_in_revision"),
 ("PRV_SOURCE_ARTIFACT","||--o{","PRV_OBSERVATION","observed_from"),
 ("PRV_OBSERVATION","||--o{","PRV_CLAIM","claim_based_on"),
 ("PRV_CLAIM","}o--o{","PRV_ACCEPTED_FACT","accepted_from_claim"),
 ("PRV_ACCEPTED_FACT","}o--||","PUB_RELEASE","accepted_in_release"),
 ("IDN_IDENTITY_MATCH","}o--||","GOV_EDITORIAL_DECISION","match_decision"),
 ("IDN_IDENTITY_CHANGE","}o--||","GOV_EDITORIAL_DECISION","change_decision"),
 ("GOV_EDITORIAL_PROPOSAL","||--o{","GOV_EDITORIAL_DECISION","proposal_decided"),
 ("PUB_RELEASE","||--o{","PUB_RELEASE_MANIFEST_ENTRY","manifest_entries"),
 ("PUB_RELEASE","||--o{","PUB_RELEASE_ACTIVATION","activations"),
 ("PUB_RELEASE","||--o{","PUB_PUBLICATION_EVENT","publication_events"),
 ("PUB_RELEASE","||--o{","CAR_SAVED_RESULT","saved_result_release"),
]
for a, card, b, label in er_rels:
    er_lines.append(f'  {a} {card} {b} : "{label}"')
# Note: Mermaid erDiagram relationship label syntax is `: label` not quoted? Use quoted safe; Mermaid supports quoted label? To be safe use unquoted ascii label.
er_lines = [ln.replace(' : "', ' : ').replace('"','') for ln in er_lines]
(STAGE03 / "logical-data-model.mmd").write_text("\n".join(er_lines) + "\n", encoding="utf-8")

# Build report JSON
BUILD_REPORT = dict(
    generated_at=GENERATED_AT,
    counts=MODEL_COUNTS,
    component_classes=dict(CLASS_COUNTS),
    attributes_mapped=len({r["source_attribute_id"] for r in ATTR_ROWS if r["source_attribute_id"]}),
    logical_attribute_rows=len(ATTR_ROWS),
    conceptual_relationship_mappings=len(LRELS),
    extra_mechanism_relationships=len(EXTRA_REL_OBJS),
    unmapped_concepts=missing_concepts,
    unknown_component_refs_in_relationships=missing_lrel_components,
    alternate_key_problems=AK_PROBLEMS,
    missing_invariants_attached=missing_inv,
    missing_requirements_attached=missing_req,
)
(STAGE03 / "raw-results").mkdir(exist_ok=True)
(STAGE03 / "raw-results" / "build-summary.json").write_text(json.dumps(BUILD_REPORT, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(BUILD_REPORT, ensure_ascii=False, indent=2))
