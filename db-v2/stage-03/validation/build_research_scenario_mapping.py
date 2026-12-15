# -*- coding: utf-8 -*-
"""Map all 87 Stage 02 research scenarios to Stage 03 logical architecture."""
from __future__ import annotations

import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE03 = HERE.parent
STAGE02 = STAGE03.parent / "stage-02"
MODEL = json.loads((STAGE03 / "logical-model.json").read_text(encoding="utf-8"))
ENTITY_TO_COMP = {}
for p in MODEL["conceptual_projection"]:
    ENTITY_TO_COMP[p["conceptual_entity_id"]] = p["logical_component"]

CLASS_MECH = {
    "К01": "identity-resolution (внутренний ID, scoped external ID, кандидаты/решение, обратимые merge/split/unmerge)",
    "К02": "core.org_relation / специализированные связи + транзакционная проверка графа/циклов и pre-release validation",
    "К03": "неизменяемый контекст (revision/version/scope) + обязательные поля применимости/period/контекст",
    "К04": "селективная бивременность: immutable versions, recorded_at/supersedes_ref, half-open interval, known_at",
    "К05": "provenance chain (source/artifact/document/edition/fragment/observation/claim/evidence/accepted_fact receipt), без требования цитаты",
    "К06": "scoped document identity (issuer+series+number) + версионируемая source_priority_policy/tie→indeterminate + conflict",
    "К07": "ADM-008/009/010: seat_semantics, отношения, query_kind, union/coverage completeness, эталон seat-aggregation-v2",
    "К08": "optimistic CAS/version/idempotency + transactional outbox/атомарная активация; сериализация только критических зон",
    "К09": "release manifest/local revisions + outbox + dependency/invalidation + полный пересчёт как эталон",
    "К10": "RBAC/permission_grant + RLS/защищённые представления + authorization_version/немедленный отзыв",
    "К11": "backup+WAL+artifact archive+derived rebuild+manifest verification (RPO/RTO проектные)",
    "К12": "extension registry + типизированные значения/отношения + специализированные модули/адаптеры",
    "К13": "ext.vocabulary_value/version с vocabulary_ref/scope + stable keys; очередь предложений/дублей",
    "К14": "ingestion adapters/parsers + raw artifact/locator/availability + observation/claim separation",
    "К15": "observation/claim candidates + evidence/review/decision; LLM/OCR не доверяется автоматически; no auto truth",
    "К16": "derived search_document + prepared E5 embedding + access filter + evidence sufficiency/refusal (CONDITIONAL)",
    "К17": "release-bound projections/invalidation; статическая узкая таблица отклонена (H17.1); физические индексы Stage05",
    "К18": "expand/contract migrations + versioned compatibility views/контракты",
    "К19": "provenance reuse/стоимость извлечения отложены (H19.1/H19.2 DEFER); ручной труд/тарифы S17",
    "К20": "реляционный recursive CTE/JOIN с проверкой доступа; предрасчитанные пути только выборочно (H20.2 CONDITIONAL)",
    "К21": "editorial proposal/revision/review/decision + optimistic CAS/idempotency; S19/UI deferred",
}

def main():
    with open(STAGE02 / "research-scenario-mapping.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out_rows = []
    for r in rows:
        ents = [x for x in r["model_entities"].split(";") if x in ENTITY_TO_COMP]
        comps = []
        for e in ents:
            c = ENTITY_TO_COMP[e]
            if c not in comps:
                comps.append(c)
        if not comps:
            comps = ["MOD-ACCESS/contracts (cross-cutting)"]
        cls = r["class_code"]
        out_rows.append({
            "scenario_id": r["mapping_id"],
            "class_code": cls,
            "priority": r["priority"],
            "topic": r["topic"],
            "action": r["action"],
            "acceptance_criterion": r["acceptance_criterion"],
            "research_status": r["research_status"],
            "current_system_status": r["current_system_status"],
            "applicability_to_model": r["applicability_to_model"],
            "conceptual_entities": r["model_entities"],
            "logical_components": ";".join(comps),
            "invariants_stage02": r["invariant_ids"],
            "architecture_mechanism": CLASS_MECH.get(cls, "см. logical-model.json/contracts"),
            "stage03_test_or_contract": (
                "contracts/seat-aggregation.json" if cls == "К07" else
                "contracts/requirement-evaluation.json" if cls == "К04" and "ADM" in r["model_entities"] else
                "contracts/publication.json" if cls == "К09" else
                "contracts/access-revocation.json" if cls == "К10" else
                "contracts/identity-resolution.json" if cls == "К01" else
                "contracts/rewrite" if False else
                "stage04-test-plan.md / validation/logical_guards.py / prototypes/pg_smoke.py"
            ),
            "required_stage04_validation": "EX-09/EX-10/EX-16/EX-18 по применимости; " + (r.get("further_check_stage") or "Stage 04"),
            "status": "MAPPED_TO_ARCHITECTURE (Stage03); not Stage04 PASS",
            "notes": ("current_system assessment=" + r.get("current_system_assessment_type", "") + "; " + (r.get("notes") or ""))[:900],
            "evidence": r.get("evidence", ""),
        })
    dest = STAGE03 / "research-scenario-mapping.csv"
    fields = list(out_rows[0].keys())
    with open(dest, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)
    print(f"wrote {len(out_rows)} scenario mappings")

if __name__ == "__main__":
    main()
