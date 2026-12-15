# -*- coding: utf-8 -*-
"""Build domain-model.json, CSV projections and Mermaid ERD from model source."""
from __future__ import annotations

import csv
import json
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from model_data import DOMAINS, ENTITIES, LIFECYCLES  # noqa: E402
from model_relations import RELATIONSHIPS  # noqa: E402
from model_registry import INVARIANTS, REQUIREMENTS, EVIDENCE  # noqa: E402

CONCEPTUAL_TYPES = [
    ("identifier", "Непрозрачный идентификатор", "Стабильный внутренний идентификатор объекта; не выводится из названия/кода.", "string"),
    ("text", "Текст", "Локализованный текст/описание; язык может быть отдельным атрибутом.", "string"),
    ("code", "Код", "Контролируемая/локальная строка кода; ведущие нули значимы; уникальность только в области.", "string"),
    ("integer", "Целое число", "Целое значение; 0 — известное значение, отсутствие — отдельный статус.", "number"),
    ("decimal", "Десятичное число", "Точное десятичное значение (не физический NUMERIC).", "number"),
    ("percentage", "Доля/уверенность", "Значение 0..1 (или 0..100% с указанием единицы).", "number"),
    ("score", "Балл", "Балл вступительного испытания/релевантности; шкала задаётся контекстом.", "number"),
    ("money", "Денежное значение с валютой", "Сумма + валюта; без валюты значение неполно.", "object"),
    ("date", "Дата", "Календарная дата без времени/зоны.", "string"),
    ("datetime", "Момент времени", "Момент с часовым поясом; время знания/решения/публикации различается.", "string"),
    ("date_interval", "Интервал дат", "Начало/конец, открытая граница или явная неизвестность; start≤end.", "object"),
    ("boolean", "Логическое значение", "true/false; false — известное отрицательное значение, не unknown.", "boolean"),
    ("enum", "Перечислимое значение", "Одно значение из контролируемого набора.", "string"),
    ("reference", "Ссылка на сущность", "Ссылка на экземпляр сущности модели; целостность проверяется.", "string"),
    ("version_label", "Метка версии", "Версия/редакция объекта/правила/схемы; не равна выпуску/публикации.", "string"),
    ("digest", "Хэш/дайджест", "Криптографический хэш содержимого/входа/результата.", "string"),
    ("expression", "Выражение/правило", "Структурированное выражение/формула (AND/OR/AT_LEAST, условие, weights); не произвольный текст без семантики.", "object"),
    ("workload", "Учебная нагрузка", "Набор видов часов/единиц (аудиторные, самостоятельные, академические/астрономические) + ЗЕТ.", "object"),
    ("duration_months", "Длительность", "Длительность в месяцах/годах с единицей.", "number"),
    ("text_list", "Список текстов", "Упорядоченный/неупорядоченный список текстовых значений.", "array"),
    ("object", "Составной объект-значение", "Типизированный составной объект (адрес, профиль интересов, payload).", "object"),
    ("unknown", "Неизвестное значение", "Явный epistemic status: unknown/not_stated/not_applicable/contradictory/unverified/extraction_failed/withheld.", "object"),
    ("typed_value", "Типизированное значение утверждения", "Значение, тип которого определяется предикатом/полем: текст, число, Money, интервал, ссылка; без универсального EAV.", "object"),
]

TYPE_NAMES = {t[0] for t in CONCEPTUAL_TYPES}

EXTRA_LIFECYCLES = [
    ("LC-COHORT", "Когорта/год набора", ["admitted", "studying", "graduated", "unknown"], {"admitted": ["studying"], "studying": ["graduated"], "graduated": [], "unknown": ["admitted", "studying", "graduated"]}),
    ("LC-RESOURCE", "Образовательный ресурс", ["active", "archived", "unavailable", "unknown"], {"active": ["archived", "unavailable"], "archived": ["active"], "unavailable": ["active"], "unknown": ["active", "archived"]}),
    ("LC-POLICY", "Политика", ["draft", "active", "archived"], {"draft": ["active", "archived"], "active": ["archived"], "archived": ["active"]}),
    ("LC-PROPOSAL-REVISION", "Ревизия предложения", ["draft", "review", "accepted", "rejected"], {"draft": ["review"], "review": ["accepted", "rejected"], "accepted": [], "rejected": []}),
    ("LC-ACTIVATION", "Активация выпуска", ["active", "ended", "cancelled"], {"active": ["ended", "cancelled"], "ended": [], "cancelled": []}),
    ("LC-TRAJECTORY", "Траектория", ["draft", "approved", "stale", "unknown"], {"draft": ["approved", "unknown"], "approved": ["stale"], "stale": ["approved"], "unknown": ["draft", "approved"]}),
    ("LC-AGGREGATION", "Агрегат", ["exact", "partial_lower_bound", "indeterminate", "conflict", "not_applicable"], {"exact": ["indeterminate", "conflict"], "partial_lower_bound": ["exact", "indeterminate", "conflict"], "indeterminate": ["exact", "conflict"], "conflict": ["indeterminate"], "not_applicable": []}),
]

WIDEN_LIFECYCLES = {
    "LC-ORG": {"planned"},
    "LC-PLAN-EDITION": {"archived"},
    "LC-TAXONOMY": {"active", "unknown"},
    "LC-ARTIFACT": {"omitted_by_request", "privacy"},
    "LC-CAREER-TEST": {"unknown"},
    "LC-REFERENCE": {"draft"},
}


def _lifecycles():
    result = {x[0]: {"lifecycle_id": x[0], "name": x[1], "states": x[2], "transitions": x[3]} for x in LIFECYCLES}
    for x in EXTRA_LIFECYCLES:
        result.setdefault(x[0], {"lifecycle_id": x[0], "name": x[1], "states": x[2], "transitions": x[3]})
    # widen shared lifecycles to include values used by different assertions
    for lid, extra in WIDEN_LIFECYCLES.items():
        if lid in result:
            for st in extra:
                if st not in result[lid]["states"]:
                    result[lid]["states"].append(st)
                    result[lid]["transitions"].setdefault(st, [])
    return result


def build():
    lifecycle_map = _lifecycles()
    entity_map = {e.id: e for e in ENTITIES}
    requirement_map = {r["id"]: r for r in REQUIREMENTS}
    invariant_map = {r["rule_id"]: r for r in INVARIANTS}
    evidence_map = {r["id"]: r for r in EVIDENCE}
    attr_map = {}
    attributes = []
    for idx, e in enumerate(ENTITIES, start=1):
        # stable attribute ids based on entity number and position
        for j, a in enumerate(e.attrs, start=1):
            aid = f"ATT-{idx:03d}-{j:02d}"
            if aid in attr_map:
                raise ValueError(f"duplicate attribute id {aid}")
            rec = {
                "attribute_id": aid,
                "entity_id": e.id,
                "semantic_name": a.name,
                "definition": a.definition,
                "conceptual_type": a.ctype,
                "unit": a.unit,
                "cardinality": a.card,
                "allowed_values": a.allowed,
                "unknown_semantics": a.unknown,
                "applicability": a.applicability,
                "temporal_characteristics": a.temporal,
                "source_requirements": e.requirements,
                "validation_rules": [x for x in [a.validation] if x],
                "mandatory": bool(a.mandatory),
            }
            if a.ctype not in TYPE_NAMES:
                raise ValueError(f"{aid}: unknown conceptual type {a.ctype}")
            attr_map[aid] = rec
            attributes.append(rec)

    entities = []
    for e in ENTITIES:
        if e.lifecycle not in lifecycle_map:
            raise ValueError(f"{e.id}: unknown lifecycle {e.lifecycle}")
        if e.domain not in {d[0] for d in DOMAINS}:
            raise ValueError(f"{e.id}: unknown domain {e.domain}")
        for req in e.requirements:
            if req not in requirement_map:
                raise ValueError(f"{e.id}: unknown requirement {req}")
        for ev in e.evidence:
            if ev not in evidence_map:
                raise ValueError(f"{e.id}: unknown evidence {ev}")
        props = [a for a in attributes if a["entity_id"] == e.id]
        mandatory = [a["attribute_id"] for a in props if a["mandatory"]]
        optional = [a["attribute_id"] for a in props if not a["mandatory"]]
        related_invs = sorted({inv["rule_id"] for inv in INVARIANTS if e.id in inv["entities"]})
        entities.append({
            "entity_id": e.id,
            "canonical_name": e.ru,
            "canonical_name_ru": e.ru,
            "canonical_name_en": e.en,
            "definition": e.definition,
            "domain": e.domain,
            "entity_kind": e.kind,
            "identity_semantics": e.identity,
            "lifecycle": e.lifecycle,
            "properties": [a["attribute_id"] for a in props],
            "mandatory_properties": mandatory,
            "optional_properties": optional,
            "applicable_contexts": [e.scope],
            "business_invariants": related_invs,
            "evidence": e.evidence,
            "scope": e.scope,
            "requirements": e.requirements,
        })

    # verify relationship refs and cardinalities
    card_re = re.compile(r"^(0\.\.1|1|0\.\.\*|1\.\.\*|[2-9]\.\.\*|[2-9]\.\.[2-9])$")
    for r in RELATIONSHIPS:
        if r.src not in entity_map or r.tgt not in entity_map:
            raise ValueError(f"{r.id}: missing endpoint {r.src}->{r.tgt}")
        if not card_re.match(r.sc) or not card_re.match(r.tc):
            raise ValueError(f"{r.id}: bad cardinality {r.sc}/{r.tc}")
        if r.opt not in {"mandatory", "optional"}:
            raise ValueError(f"{r.id}: bad optionality {r.opt}")
        if r.lifecycle not in lifecycle_map:
            raise ValueError(f"{r.id}: bad lifecycle {r.lifecycle}")

    relationships = [{
        "relationship_id": r.id,
        "source_entity": r.src,
        "target_entity": r.tgt,
        "semantic_name": r.name,
        "definition": r.definition,
        "source_cardinality": r.sc,
        "target_cardinality": r.tc,
        "optionality": r.opt,
        "lifecycle": r.lifecycle,
        "context": r.context,
        "temporal_characteristics": r.temporal,
        "constraints": [x for x in [r.constraints] if x],
        "examples": [r.example],
        "counterexamples": [r.counter],
    } for r in RELATIONSHIPS]

    for inv in INVARIANTS:
        for x in inv["entities"]:
            if x not in entity_map:
                raise ValueError(f"{inv['rule_id']}: missing entity {x}")
    for req in REQUIREMENTS:
        for x in req.get("entities", []):
            if x not in entity_map:
                raise ValueError(f"{req['id']}: missing entity {x}")
        for x in req.get("invariants", []):
            if x not in invariant_map:
                raise ValueError(f"{req['id']}: missing invariant {x}")

    # add requirements / invariants coverage to records
    for req in REQUIREMENTS:
        req["covered_by_entities"] = req.get("entities", [])
        req["covered_by_invariants"] = req.get("invariants", [])
        req["status"] = "specified"
        req["category_label"] = {"A": "existing", "B": "required", "C": "perspective"}[req["category"]]
    # Only list as executable those invariants with a concrete check in the
    # reference engine/oracles/tests.  The remaining ones are explicit
    # conceptual constraints, not silently "tested".
    EXECUTABLE_IDS = {
        "INV-ORG-001", "INV-ORG-003", "INV-ORG-004",
        "INV-PRG-005",
        "INV-ADM-001", "INV-ADM-002", "INV-ADM-003", "INV-ADM-004", "INV-ADM-006", "INV-ADM-007",
        "INV-CUR-001", "INV-CUR-002", "INV-CUR-003",
        "INV-CLS-001", "INV-CLS-002",
        "INV-PRV-001", "INV-PRV-004",
        "INV-TMP-001", "INV-TMP-002", "INV-TMP-003",
        "INV-IDN-002", "INV-IDN-003",
        "INV-UNC-001", "INV-UNC-002",
        "INV-CAR-001", "INV-CAR-002", "INV-CAR-003",
        "INV-GOV-001", "INV-PUB-001", "INV-PUB-002",
        "INV-EXT-001", "INV-REF-001",
    }
    for inv in INVARIANTS:
        inv["covered_by_entities"] = inv["entities"]
        inv["status"] = "specified"
        inv["executable"] = inv["rule_id"] in EXECUTABLE_IDS
        inv["check_kind"] = "executable" if inv["executable"] else "conceptual"

    model = {
        "model_id": "andromeda-domain-model",
        "model_version": "2.0.1-stage02.1",
        "stage": "02",
        "status": "reviewed",
        "generated_at": "2026-12-15",
        "product_baseline": {
            "repository": "https://github.com/artemnoor/andromeda",
            "commit": "70d780f3d0c59f3ca2b6b8428136d039af93cfd7",
            "tag": "v1.0.1",
            "schema_revision": "d1f4c7a92b60",
        },
        "research_baseline": {
            "repository": "https://github.com/artemnoor/andromeda-db-research",
            "branch": "db-v2/stage-01-audit",
            "commit": "d657348e07eefe6c0432b76430ee47afd743df93",
        },
        "domains": [{"domain_id": d[0], "name": d[1], "code": d[2], "definition": d[3], "classification": d[4]} for d in DOMAINS],
        "conceptual_types": [{"type_id": t[0], "name": t[1], "definition": t[2], "value_shape": t[3]} for t in CONCEPTUAL_TYPES],
        "entities": entities,
        "attributes": attributes,
        "relationships": relationships,
        "invariants": INVARIANTS,
        "lifecycles": list(lifecycle_map.values()),
        "requirements": REQUIREMENTS,
        "evidence": EVIDENCE,
        "counts": {
            "domains": len(DOMAINS),
            "entities": len(entities),
            "attributes": len(attributes),
            "relationships": len(relationships),
            "invariants": len(INVARIANTS),
            "requirements": len(REQUIREMENTS),
            "evidence": len(EVIDENCE),
            "lifecycles": len(lifecycle_map),
        },
    }
    return model


def write_csv(path, rows, fieldnames):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in fieldnames})


def main():
    m = build()
    with open(os.path.join(STAGE, "domain-model.json"), "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=2)
    # entity CSV
    write_csv(os.path.join(STAGE, "entities.csv"), [{
        "entity_id": e["entity_id"],
        "canonical_name": e["canonical_name"],
        "canonical_name_ru": e["canonical_name_ru"],
        "canonical_name_en": e["canonical_name_en"],
        "domain": e["domain"],
        "entity_kind": e["entity_kind"],
        "definition": e["definition"],
        "identity_semantics": e["identity_semantics"],
        "lifecycle": e["lifecycle"],
        "mandatory_properties": ";".join(e["mandatory_properties"]),
        "optional_properties": ";".join(e["optional_properties"]),
        "applicable_contexts": ";".join(e["applicable_contexts"]),
        "business_invariants": ";".join(e["business_invariants"]),
        "requirements": ";".join(e["requirements"]),
        "evidence": ";".join(e["evidence"]),
        "scope": e["scope"],
    } for e in m["entities"]], ["entity_id", "canonical_name", "canonical_name_ru", "canonical_name_en", "domain", "entity_kind", "definition", "identity_semantics", "lifecycle", "mandatory_properties", "optional_properties", "applicable_contexts", "business_invariants", "requirements", "evidence", "scope"])
    # attributes
    write_csv(os.path.join(STAGE, "attributes.csv"), [{
        "attribute_id": a["attribute_id"],
        "entity_id": a["entity_id"],
        "semantic_name": a["semantic_name"],
        "definition": a["definition"],
        "conceptual_type": a["conceptual_type"],
        "unit": a["unit"],
        "cardinality": a["cardinality"],
        "allowed_values": a["allowed_values"],
        "unknown_semantics": a["unknown_semantics"],
        "applicability": a["applicability"],
        "temporal_characteristics": a["temporal_characteristics"],
        "source_requirements": ";".join(a["source_requirements"]),
        "validation_rules": ";".join(a["validation_rules"]),
        "mandatory": "true" if a["mandatory"] else "false",
    } for a in m["attributes"]], ["attribute_id", "entity_id", "semantic_name", "definition", "conceptual_type", "unit", "cardinality", "allowed_values", "unknown_semantics", "applicability", "temporal_characteristics", "source_requirements", "validation_rules", "mandatory"])
    # relationships
    write_csv(os.path.join(STAGE, "relationships.csv"), [{
        "relationship_id": r["relationship_id"],
        "source_entity": r["source_entity"],
        "target_entity": r["target_entity"],
        "semantic_name": r["semantic_name"],
        "definition": r["definition"],
        "source_cardinality": r["source_cardinality"],
        "target_cardinality": r["target_cardinality"],
        "optionality": r["optionality"],
        "lifecycle": r["lifecycle"],
        "context": r["context"],
        "temporal_characteristics": r["temporal_characteristics"],
        "constraints": ";".join(r["constraints"]),
        "examples": " | ".join(r["examples"]),
        "counterexamples": " | ".join(r["counterexamples"]),
    } for r in m["relationships"]], ["relationship_id", "source_entity", "target_entity", "semantic_name", "definition", "source_cardinality", "target_cardinality", "optionality", "lifecycle", "context", "temporal_characteristics", "constraints", "examples", "counterexamples"])
    # invariants
    write_csv(os.path.join(STAGE, "business-invariants.csv"), [{
        "rule_id": inv["rule_id"],
        "name": inv["name"],
        "formal_description": inv["formal"],
        "business_rationale": inv["rationale"],
        "affected_entities": ";".join(inv["entities"]),
        "scope": inv["scope"],
        "exceptions": inv["exceptions"],
        "allowed_states": inv["allowed"],
        "forbidden_states": inv["forbidden"],
        "conceptual_check": inv["check"],
        "source_requirement": inv["source"],
        "executable": "true" if inv.get("executable") else "false",
    } for inv in m["invariants"]], ["rule_id", "name", "formal_description", "business_rationale", "affected_entities", "scope", "exceptions", "allowed_states", "forbidden_states", "conceptual_check", "source_requirement", "executable"])
    # requirements
    write_csv(os.path.join(STAGE, "requirements-traceability.csv"), [{
        "requirement_id": r["id"],
        "title": r["title"],
        "category": r["category"],
        "category_label": r["category_label"],
        "domain": r["domain"],
        "priority": r["priority"],
        "description": r["description"],
        "source": r["source"],
        "entities": ";".join(r.get("entities", [])),
        "invariants": ";".join(r.get("invariants", [])),
        "tests": ";".join(r.get("tests", [])),
        "status": r["status"],
    } for r in m["requirements"]], ["requirement_id", "title", "category", "category_label", "domain", "priority", "description", "source", "entities", "invariants", "tests", "status"])
    # evidence register
    write_csv(os.path.join(STAGE, "evidence-register.csv"), m["evidence"], ["id", "title", "type", "publisher", "locator", "retrieved_at", "sha256", "fragment", "used_for", "public"])
    # simple ERD grouped by domain (strict Mermaid)
    lines = ["erDiagram"]
    for e in m["entities"]:
        lines.append(f'  {e["entity_id"].replace("-", "_")} {{')
        for aid in e["mandatory_properties"][:4]:
            a = next(x for x in m["attributes"] if x["attribute_id"] == aid)
            name = re.sub(r"[^A-Za-z0-9_]", "_", a["semantic_name"])
            lines.append(f"    {name}")
        lines.append("  }")
    key_rels = [r for r in m["relationships"] if r["relationship_id"] in {
        "REL-001", "REL-002", "REL-018", "REL-021", "REL-024", "REL-032", "REL-036", "REL-040", "REL-043", "REL-052", "REL-075", "REL-082", "REL-086", "REL-097", "REL-102", "REL-107", "REL-110", "REL-115", "REL-120", "REL-135", "REL-142", "REL-144", "REL-147", "REL-166", "REL-167", "REL-170",
    }]
    for r in key_rels:
        lines.append(f'  {r["source_entity"].replace("-", "_")} ||--o{{ {r["target_entity"].replace("-", "_")} : {r["semantic_name"]}')
    with open(os.path.join(STAGE, "conceptual-erd.mmd"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(json.dumps(m["counts"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
