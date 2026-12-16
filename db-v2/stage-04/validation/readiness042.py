"""Build the Stage 04.2 readiness overlay while retaining the accepted experiment criteria."""
import csv
from collections import Counter
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
UPSTREAM = STAGE.parent / "stage-03"
INTEGRATED = "raw-results/integrated042.json"
DOMAIN = "raw-results/domain042.json"
CONTRACT = "raw-results/contract042.json"
PROOFS = "raw-results/proofs042.json"
HTTP = "raw-results/http042.json;raw-results/independent042.json"
RESIDUAL = "raw-results/residual042.json;source-residual042.csv"

MAPPED = {
    INTEGRATED: """prg.program adm.competition_pool adm.entrance_exam adm.requirement_rule_set adm.requirement_node
    adm.tuition_statement cur.curriculum_plan cur.curriculum_revision prv.source prv.source_artifact prv.document
    prv.document_edition prv.document_fragment prv.observation prv.accepted_fact gov.editorial_review
    gov.editorial_decision pub.release pub.release_manifest_entry pub.release_validation pub.release_activation pub.publication_event""",
    DOMAIN: """adm.entrance_exam adm.requirement_rule_set adm.requirement_node adm.rule_exception adm.achievement_rule
    adm.requirement_fact adm.requirement_evaluation cls.classification_result car.career_test car.career_test_version
    car.test_question car.test_attempt car.test_result car.recommendation_algorithm car.recommendation car.saved_result
    car.saved_result_event""",
    CONTRACT: """prv.accepted_fact ext.extension_definition ext.typed_extension_value ext.extension_relation""",
    PROOFS: """adm.seat_allocation adm.allocation_relation adm.seat_aggregate prv.completeness_proof""",
    HTTP: """pub.release search.search_document gov.actor gov.role gov.permission gov.permission_grant""",
    RESIDUAL: """adm.tuition_statement""",
}
WORK = {
    "core.": (1, "Проверить организационные версии и типизированные связи, включая совместную реализацию"),
    "prg.": (2, "Связать направление, профиль, программу и реализацию с документами, периодами и выпуском"),
    "adm.": (3, "Проверить полный путь кампании с неизвестными значениями, исключениями и расчётом области"),
    "cur.": (5, "Проверить редакции, компоненты, блоки, дисциплины и группы выбора в одном выпуске"),
    "prv.": (6, "Проверить документ, его редакцию, фрагмент, утверждение и конкурирующие доказательства"),
    "idn.": (7, "Проверить устойчивую идентичность, внешние ключи, слияние, отмену и историю"),
    "ing.": (7, "Проверить повтор, откат, ошибки и трассировку реального пакетного импорта"),
    "gov.": (7, "Проверить происхождение, историю решений и конфликт полномочий"),
    "cls.": (8, "Проверить классификацию в версиях 16/22, переходы и ревью спорных соответствий"),
    "car.": (9, "Повторить на продуктовых контрактах и наборах теста, включая полный жизненный цикл результата"),
    "pub.": (10, "Проверить инварианты полного манифеста, атомарность, replay и восстановление"),
    "search.": (10, "Проверить область, отказ, корректность поиска и согласованность проекций"),
    "ext.": (10, "Проверить изоляцию регистрацию, контексты версий и полный жизненный цикл расширения"),
}
RETURNS = {
    "cur.educational_resource": "Подключить при появлении официального ресурса с владельцем и правилами доступа",
    "car.promotion": "Подключить после подтверждения активных продуктовых сценариев и политики продвижения",
    "car.promotion_rule": "Подключить при утверждённой проверяемой политике влияния на рекомендацию",
    "gov.analytics_event": "Подключить после утверждения метрик, роли потребителя и правового основания",
    "gov.analytics_metric": "Подключить при подтверждённой постановке метрики и происхождении событий",
    "search.embedding": "Включать после подтверждения качества, пользы, бюджета и отзыва на независимых вопросах",
    "deferred.event": "Вернуть при согласованном самостоятельном сценарии с владельцем, данными и проверкой",
}


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write(name, rows):
    with (STAGE / name).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def category(entity):
    ident, kind = entity["logical_id"], entity["representation_kind"]
    if ident in RETURNS:
        if ident == "search.embedding":
            return "conditional_optimization"
        return "deferred" if kind == "deferred_component" else "prospective_extension"
    if kind == "derived_view":
        return "derived_view"
    if kind == "external_reference":
        return "external"
    if (ident.startswith(("prv.", "idn.", "ing.", "gov.", "pub.", "ext."))
            or ident in {"prg.classifier_entry", "prg.education_standard", "core.external_organization"}):
        return "necessary_support"
    return "mandatory_core"


def main():
    source = read(UPSTREAM / "logical-entities.csv")
    historical = {x["logical_id"]: x for x in read(STAGE / "component-representation.csv")}
    assert len(source) == len(historical) == 101 and {x["logical_id"] for x in source} == set(historical)
    rows = []
    overlays = {}
    for item in source:
        ident = item["logical_id"]
        old = historical[ident]
        tag = category(item)
        proof = [log for log, names in MAPPED.items() if ident in names.split()]
        for path in ";".join(proof).split(";") if proof else []:
            assert (STAGE / path).is_file()
        rank, criterion = WORK.get(ident.split(".")[0]+".", (11, "Применить условие возврата"))
        if ident == "adm.tuition_statement":
            rank = 4
        if ident.startswith("gov.permission") or ident in {"gov.actor","gov.role"}:
            rank = 10
        required = ident not in RETURNS
        specific = ";".join(proof)
        rows.append({"logical_id": ident, "normative_kind": item["representation_kind"],
                     "normative_extension_policy": item["extension_policy"], "classification": tag,
                     "queue": rank if required else "", "stage041_status": old["status"],
                     "additional_042_evidence": specific, "decision_a": "PARTIAL" if required and proof else
                         ("OPEN" if required else "DEFERRED_BY_SCOPE"),
                     "stage05_acceptance_condition": criterion if required else RETURNS[ident],
                     "normative_invariants": item["invariants"], "normative_requirements": item["requirements"]})
        for ref in (item["invariants"]+";"+item["requirements"]).split(";"):
            if ref and specific:
                overlays.setdefault(ref, set()).update(specific.split(";"))
    write("implementation-readiness.csv", sorted(rows, key=lambda x: (int(x["queue"] or 99), x["logical_id"])))
    criteria = []
    for filename, key, count in (("invariant-verification.csv", "invariant_id", 50),
                                 ("requirements-traceability.csv", "requirement_id", 66)):
        base = read(STAGE / filename)
        assert len(base) == count
        for row in base:
            ref = row[key]
            additional = ";".join(sorted(overlays.get(ref, [])))
            progress = {"INV-ADM-004": ("PARTIAL",
                        "Исключения, сроки, равный приоритет и неизвестные испытаны в SQL. "
                        "Открыты полный набор эффектов и сквозное соответствие реальным правилам.")}
            status, remaining = progress.get(ref, (row["status"], row["limitations"]))
            criteria.append({"criterion": ref, "stage041_status": row["status"], "status_042": status,
                             "prior_evidence": row["stage04_evidence"],
                             "new_related_evidence": additional, "remaining_original_criterion": remaining,
                             "scope": "Связанный прогон части критерия" if additional else "Покрытие Stage 04.1"})
    write("readiness-evidence042.csv", criteria)

    original = read(STAGE / "obligation-verification.csv")
    assert len(original) == 24
    gates = {2: ("no", "no", "yes", "yes"),
             19: ("yes_structured_only", "no", "yes", "yes"),
             23: ("yes_full_core", "no", "yes", "yes")}
    obligations = []
    for row in original:
        num = int(row["obligation_id"].split("-")[1])
        values = gates.get(num, tuple(row["stage04_blocks_"+field] for field in
                           ("physical_implementation","data_migration","operations","production")))
        obligations.append(dict(obligation_id=row["obligation_id"], status_041=row["stage04_status"],
                                gate_a=values[0], gate_b=values[1], gate_c=values[2], gate_d=values[3],
                                latest_evidence={2: HTTP, 18: INTEGRATED, 19: HTTP, 20: CONTRACT,
                                                 22: CONTRACT, 23: INTEGRATED}.get(num,row["evidence"]),
                                residual_criterion=row["remaining_resource"]))
    write("readiness-obligations042.csv", obligations)
    benchmark = "raw-results/benchmark-stage042-high-rate.json"
    recovery = "raw-results/recovery042.json"
    checks = {
        "EX-21": PROOFS + ";" + INTEGRATED,
        "EX-15": CONTRACT, "EX-16": benchmark, "EX-20": INTEGRATED + ";" + CONTRACT,
        "EX-22": INTEGRATED + ";" + recovery, "EX-23": HTTP, "EX-24": INTEGRATED, "EX-26": CONTRACT,
        "SC-07": CONTRACT, "SC-10": PROOFS, "SC-11": PROOFS, "SC-12": PROOFS, "SC-13": DOMAIN,
        "SC-15": DOMAIN, "SC-18": INTEGRATED, "SC-21": HTTP, "SC-22": HTTP, "SC-25": recovery,
        "SC-26": recovery, "SC-27": CONTRACT, "SC-28": CONTRACT, "SC-32": INTEGRATED,
        "SC-33": PROOFS, "SC-34": INTEGRATED, "SC-35": HTTP, "SC-36": HTTP, "SC-40": CONTRACT,
        "SC-41": INTEGRATED, "SC-42": HTTP,
    }
    runs = []
    for filename, key, past, count in (("experiment-results.csv", "id", "raw", 28),
                                        ("scenario-results.csv", "scenario_id", "evidence", 42)):
        source = read(STAGE / filename)
        assert len(source) == count
        for row in source:
            ident = row[key]
            additional = checks.get(ident, "")
            runs.append({"original_trial": ident, "status_042": row["status"], "prior_evidence": row[past],
                         "additional_evidence": additional, "original_matrix": filename})
    write("stage042-run-index.csv", runs)
    print("Components:", dict(Counter(x["classification"] for x in rows)))
    print("Gate A:", dict(Counter(x["decision_a"] for x in rows)))
    print("Related evidence:", sum(bool(x["new_related_evidence"]) for x in criteria), "/", len(criteria))


if __name__ == "__main__":
    main()
