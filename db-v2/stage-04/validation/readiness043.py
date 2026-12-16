"""Append Stage 04.3 coverage without changing previously recorded acceptance criteria."""
import json

from readiness042 import STAGE, read, write

CORE = "raw-results/core043.json"
REVIEW = "raw-results/independent043.json"
RECOVERY = "raw-results/recovery043.json"
ROADMAP = "implementation-roadmap.md"

COVERAGE = (
    ("05.1", CORE, """core.organization core.org_unit core.campus core.org_relation core.entity_designation
      core.joint_agreement prg.direction prg.program prg.profile prg.implementation prg.education_standard
      idn.external_identifier"""),
    ("05.2", CORE, """adm.campaign adm.offering adm.competition_pool adm.offering_pool_participation
      adm.requirement_rule_set adm.requirement_node adm.rule_exception adm.achievement_rule
      adm.requirement_evaluation adm.seat_allocation adm.seat_aggregate adm.tuition_statement prv.completeness_proof"""),
    ("05.3", CORE, """cur.curriculum_plan cur.curriculum_revision cur.cohort cur.curriculum_block cur.discipline
      cur.plan_component cur.choice_group cls.taxonomy cls.taxonomy_version cls.taxonomy_category
      cls.classification_run cls.classification_result cls.classification_review"""),
    ("05.4", CORE+";"+REVIEW, """prv.source prv.source_artifact prv.document prv.document_edition
      prv.document_fragment prv.observation prv.accepted_fact prv.evidence_link"""),
    ("05.5", CORE+";"+RECOVERY, """pub.release pub.release_validation pub.release_manifest_entry
      pub.release_activation pub.publication_event gov.editorial_review gov.editorial_decision"""),
    ("05.6", CORE+";"+REVIEW, """gov.actor gov.role gov.permission gov.permission_grant ext.extension_definition
      ext.typed_extension_value ext.extension_relation"""),
    ("05.7", CORE, "search.search_document"),
)

CONFIRMED = {
    "INV-CUR-002": (CORE+";"+REVIEW, "Физический FK к ревизии и отказ от несовместимой закреплённой версии."),
    "INV-CUR-003": (CORE, "Наблюдаемые планы остаются в выпуске при отсутствии исходной редакции документа."),
    "INV-CUR-005": (CORE, "Контрольная строка сохранила две формы; неизвестные формы исходных строк остались NULL."),
    "INV-CLS-001": (CORE+";"+REVIEW, "Высокая уверенность не утверждает результат и не меняет производную статистику."),
    "INV-PUB-001": (CORE+";"+REVIEW, "Один указатель выпуска, точная замкнутость, неизменяемые версии, rollback."),
    "INV-PUB-002": (CORE+";"+RECOVERY, "Возврат отдельной активацией и согласованное восстановление манифеста."),
}
PARTIAL = {
    "INV-ORG-001": (CORE, "Проверены типизированные связи, область и неизвестное подчинение."),
    "INV-ORG-003": (CORE+";"+REVIEW, "Проверены совпадающие и непересекающиеся периоды в графе выпуска."),
    "INV-ORG-004": (CORE+";"+REVIEW, "Синтетическое соглашение, две области, роль и отзыв."),
    "INV-PRG-001": (CORE, "Реальные профили с совпавшим кодом сохранены под разными идентификаторами."),
    "INV-PRG-005": (CORE, "Изменение названия и выпускающей кафедры при стабильном UUID."),
    "INV-TMP-002": (CORE+";"+REVIEW, "История именованного выпуска сохранена; полная семантика времени commit остаётся открытой."),
    "INV-CLS-002": (CORE, "Две таксономии, версии и отказ по ссылке на категорию чужой таксономии."),
    "INV-CLS-003": (CORE, "Версия метода, входной digest, разные результаты и историческая версия; метод контроля синтетический."),
    "INV-ADM-003": (CORE, "В расширенном выпуске проверены AND, OR и AT_LEAST."),
    "INV-ADM-004": (CORE, "Контрольный результат pass/fail/unknown для исключения; реальные правовые основания открыты."),
    "INV-EXT-001": (CORE, "Число, текст, boolean и ссылка с проверками области, единиц, версии и конкуренции."),
}

OBLIGATIONS = {
    1: "05.8 и B: слепая разметка для переноса модели на новые вузы.",
    2: "05.8 и C: нормативные долгие прогоны, повторы и стресс, условия локального допуска A от них не зависят.",
    3: "05.8 и D: фактические тарифы для параметрического расчёта.",
    4: "05.5 и C: пять реальных редакторов после локального допуска.",
    5: "B: полные исходные редакции ИТМО и УрФУ и многовузовская сверка.",
    6: "05.1/05.6 и B: действительное соглашение и реальные области; в A проверен синтетический контроль.",
    7: "05.3 и B: исторические классификации и сопоставление таксономий по строкам.",
    9: "D: production parity отдельно от изолированного допуска.",
    14: "05.8 и B: исходные исторические классификации, включая спорные результаты.",
    19: "05.7: структурированная выдача подтверждена отдельно; E5 опционален до доказательства пользы и прав.",
    20: "05.4 и B: исторические NULL и полная семантика ретрокоррекции.",
    23: "05.8/C/D: parity полного состава отдельно, PostgreSQL 16.12 развернут и проверен для 63 компонентов.",
    24: "05.8 и D: реальные ставки хранения и измеренный объём.",
}


def main():
    report=json.loads((STAGE/CORE).read_text(encoding="utf-8"))
    counts=report["first_release"]["components"]
    assert sum(counts.values())==63 and len(counts)==19
    assert sum(x["rows"] for x in report["first_release"]["plans"])==328
    for name in (REVIEW,RECOVERY,ROADMAP):
        assert (STAGE/name).is_file()
    mapping={component:(block,evidence) for block,evidence,components in COVERAGE for component in components.split()}

    rows=read(STAGE/"implementation-readiness.csv")
    assert len(rows)==101
    for row in rows:
        stage,evidence=mapping.get(row["logical_id"], ("",""))
        row.update(stage043_block=stage,stage043_evidence=evidence,
                   stage043_scope="Подтверждённая часть блока" if stage else "Без нового вывода о компоненте")
    write("implementation-readiness.csv",rows)

    rows=read(STAGE/"readiness-evidence042.csv")
    assert len(rows)==116
    for row in rows:
        criterion=row["criterion"]
        evidence,scope=(CONFIRMED | PARTIAL).get(criterion,("",""))
        status="CONFIRMED_EXPERIMENT_SCOPE" if criterion in CONFIRMED else "PARTIAL" if criterion in PARTIAL else ""
        row.update(stage043_scope_status=status,stage043_evidence=evidence,stage043_verified_scope=scope)
    write("readiness-evidence042.csv",rows)

    rows=read(STAGE/"readiness-obligations042.csv")
    assert len(rows)==24
    for row in rows:
        n=int(row["obligation_id"].split("-")[1])
        row["stage043_block_impact"]=OBLIGATIONS.get(n,row["residual_criterion"])
    write("readiness-obligations042.csv",rows)

    rows=read(STAGE/"stage042-run-index.csv")
    assert len(rows)==70
    affected={
        **dict.fromkeys(("EX-01","EX-03","EX-08","EX-20","EX-21","EX-22","EX-26","SC-03","SC-07","SC-13",
                         "SC-15","SC-18","SC-19","SC-25","SC-27","SC-32","SC-33","SC-34","SC-40","SC-41"),CORE),
        **dict.fromkeys(("EX-10","EX-23","SC-22","SC-29","SC-35","SC-36","SC-42"),CORE+";"+REVIEW),
        **dict.fromkeys(("EX-11","SC-26"),RECOVERY),
    }
    for row in rows:
        row["stage043_evidence"]=affected.get(row["original_trial"],"")
    write("stage042-run-index.csv",rows)
    print("Stage 04.3 coverage: 101 components, 116 criteria, 24 obligations, 70 original trials.")


if __name__=="__main__":
    main()
