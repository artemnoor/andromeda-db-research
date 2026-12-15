# -*- coding: utf-8 -*-
"""Conceptual relationships, invariants, requirements and evidence registry."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class R:
    id: str
    src: str
    tgt: str
    name: str
    definition: str
    sc: str
    tc: str
    opt: str = "optional"
    lifecycle: str = "LC-RELATION"
    context: str = "all"
    temporal: str = "validity_period"
    constraints: str = ""
    example: str = ""
    counter: str = ""


def rel(*args, **kwargs):
    r = R(*args, **kwargs)
    if not r.example:
        r.example = f"Допустимый пример: экземпляр {r.src} связан с {r.tgt} в указанном контексте и периоде."
    if not r.counter:
        r.counter = f"Контрпример: связь {r.src}→{r.tgt} без обязательного контекста/периода или с нарушением кардинальности."
    return r


RELATIONSHIPS = [
    # organizations
    rel("REL-001", "ORG-001", "ORG-003", "has_unit", "Организация имеет подразделение (тип задаётся отдельно, не универсальная иерархия).", "0..*", "1", "optional", context="organization"),
    rel("REL-002", "ORG-003", "ORG-004", "has_unit_type", "Подразделение имеет тип из справочника.", "1", "1..*", "mandatory", context="organization"),
    rel("REL-003", "ORG-005", "ORG-001", "relation_from_organization", "Организация-источник организационного отношения.", "0..1", "0..*", "optional", context="relation"),
    rel("REL-004", "ORG-005", "ORG-003", "relation_from_unit", "Подразделение-источник организационного отношения.", "0..1", "0..*", "optional", context="relation"),
    rel("REL-005", "ORG-005", "ORG-001", "relation_to_organization", "Организация-цель организационного отношения.", "0..1", "0..*", "optional", context="relation"),
    rel("REL-006", "ORG-005", "ORG-003", "relation_to_unit", "Подразделение-цель организационного отношения.", "0..1", "0..*", "optional", context="relation"),
    rel("REL-007", "ORG-003", "ORG-006", "located_at_campus", "Подразделение расположено/ведёт деятельность в кампусе.", "0..*", "0..*", "optional", context="territorial", temporal="validity_period",
        example="Кафедра ИУ9 МГТУ имеет адрес в Москве; институты ИТМО имеют разные адреса.", counter="Нельзя выводить административное подчинение из общего адреса."),
    rel("REL-008", "ORG-001", "ORG-006", "operates_campus", "Организация эксплуатирует/использует кампус.", "0..*", "1..*", "optional", context="territorial"),
    rel("REL-009", "ORG-007", "ORG-001", "designates_organization", "Обозначение относится к организации.", "0..*", "1", "optional", context="name"),
    rel("REL-010", "ORG-007", "ORG-003", "designates_unit", "Обозначение относится к подразделению.", "0..*", "1", "optional", context="name"),
    rel("REL-011", "ORG-008", "ORG-001", "identifies_organization", "Внешний идентификатор идентифицирует организацию в области издателя.", "0..*", "1", "optional", context="identity"),
    rel("REL-012", "ORG-008", "ORG-003", "identifies_unit", "Внешний идентификатор идентифицирует подразделение.", "0..*", "1", "optional", context="identity"),
    rel("REL-013", "ORG-008", "PRG-004", "identifies_direction", "Внешний идентификатор идентифицирует направление в организации.", "0..*", "1", "optional", context="identity"),
    rel("REL-014", "ORG-008", "PRG-005", "identifies_program", "Внешний идентификатор идентифицирует программу.", "0..*", "1", "optional", context="identity"),
    rel("REL-015", "ORG-009", "PRG-005", "agreement_for_program", "Соглашение относится к совместной программе.", "0..1", "1..*", "mandatory", context="joint_program"),
    rel("REL-016", "ORG-009", "ORG-001", "agreement_participant", "Организация-участник соглашения; роль участия фиксируется отдельно.", "2..*", "0..*", "mandatory", context="joint_program"),
    rel("REL-017", "ORG-009", "PRV-004", "agreement_document", "Редакция документа соглашения; может отсутствовать/быть неизвестной.", "0..1", "0..*", "optional", context="joint_program"),
    # programs
    rel("REL-018", "PRG-004", "ORG-001", "direction_of_organization", "Направление реализуется организацией.", "1", "0..*", "mandatory", context="program"),
    rel("REL-019", "PRG-004", "PRG-002", "direction_uses_classifier_entry", "Направление ссылается на запись внешнего классификатора (если применимо).", "0..1", "0..*", "optional", context="program"),
    rel("REL-020", "PRG-004", "PRG-001", "direction_has_level", "Направление имеет уровень образования.", "1", "0..*", "mandatory", context="program"),
    rel("REL-021", "PRG-005", "PRG-004", "program_within_direction", "Программа относится к направлению в организации.", "1", "0..*", "mandatory", context="program"),
    rel("REL-022", "PRG-005", "ORG-001", "program_owned_by_organization", "Организация-владелец/ответственная за программу; совместная программа имеет несколько участников.", "1..*", "0..*", "mandatory", context="program"),
    rel("REL-023", "PRG-006", "PRG-005", "profile_of_program", "Профиль/специализация относится к программе.", "1", "0..*", "optional", context="program"),
    rel("REL-024", "PRG-007", "PRG-005", "implementation_of_program", "Реализация является вариантом программы.", "1", "1..*", "mandatory", context="program"),
    rel("REL-025", "PRG-007", "ORG-006", "implementation_at_campus", "Реализация ведётся в кампусе.", "0..*", "0..*", "optional", context="program"),
    rel("REL-026", "PRG-007", "ORG-003", "implementation_delivered_by_unit", "Подразделение участвует в реализации программы; роль — в атрибутах/уточняющем отношении.", "0..*", "0..*", "optional", context="program"),
    rel("REL-027", "PRG-004", "PRG-003", "direction_follows_standard", "Направление связано с образовательным стандартом (если применимо).", "0..*", "0..*", "optional", context="program"),
    rel("REL-028", "PRG-005", "PRG-003", "program_follows_standard", "Программа следует образовательному стандарту.", "0..*", "0..*", "optional", context="program"),
    # admission
    rel("REL-030", "ADM-001", "ORG-001", "campaign_of_organization", "Кампания проводится организацией.", "1", "0..*", "mandatory", context="admission"),
    rel("REL-031", "ADM-002", "ADM-001", "event_of_campaign", "Этап/срок относится к кампании.", "1", "1..*", "mandatory", context="admission"),
    rel("REL-032", "ADM-003", "ADM-001", "offering_in_campaign", "Предложение входит в кампанию.", "1", "0..*", "mandatory", context="admission"),
    rel("REL-033", "ADM-003", "PRG-007", "offering_of_implementation", "Предложение основано на реализации программы.", "1", "0..*", "mandatory", context="admission"),
    rel("REL-034", "ADM-003", "PRG-004", "offering_for_direction", "Предложение относится к направлению.", "1", "0..*", "mandatory", context="admission"),
    rel("REL-035", "ADM-003", "ORG-003", "offering_by_department", "Подразделение, указанное в предложении/ответственное.", "0..1", "0..*", "optional", context="admission"),
    rel("REL-036", "ADM-007", "ADM-001", "pool_in_campaign", "Пул входит в кампанию.", "1", "0..*", "mandatory", context="admission"),
    rel("REL-037", "ADM-007", "ADM-004", "pool_funding_type", "Пул использует форму финансирования.", "0..1", "0..*", "optional", context="admission"),
    rel("REL-038", "ADM-007", "ADM-005", "pool_quota_type", "Пул использует категорию квоты.", "0..1", "0..*", "optional", context="admission"),
    rel("REL-039", "ADM-007", "ORG-002", "pool_target_customer", "Пул целевого приёма связан с организацией-заказчиком.", "0..1", "0..*", "optional", context="admission"),
    rel("REL-040", "ADM-008", "ADM-007", "allocation_for_pool", "Распределение мест относится к пулу.", "0..1", "0..*", "optional", context="allocation"),
    rel("REL-041", "ADM-008", "ADM-003", "allocation_for_offering", "Распределение мест относится к предложению.", "0..1", "0..*", "optional", context="allocation"),
    rel("REL-042", "ADM-008", "PRG-004", "allocation_for_direction", "Распределение мест относится к направлению.", "0..1", "0..*", "optional", context="allocation"),
    rel("REL-043", "ADM-008", "ADM-008", "allocation_parent", "Дочернее/детализированное распределение ссылается на родительское.", "0..1", "0..*", "optional", context="allocation", temporal="validity_period",
        example="Общий пул 100 мест и дочерние квоты 20/30, которые не суммируются с родителем.", counter="Ребёнок без родителя и с distribution_kind=child_allocation недопустим."),
    rel("REL-044", "ADM-008", "ADM-009", "allocation_overlap_group", "Распределение участвует в группе пересечения.", "0..*", "0..*", "optional", context="allocation"),
    rel("REL-045", "ADM-009", "ADM-008", "overlap_allocation_a", "Первое распределение отношения пересечения.", "1", "0..*", "mandatory", context="allocation"),
    rel("REL-046", "ADM-009", "ADM-008", "overlap_allocation_b", "Второе распределение отношения пересечения.", "1", "0..*", "mandatory", context="allocation"),
    rel("REL-047", "ADM-010", "ADM-008", "aggregation_includes_allocation", "Агрегат включает распределение (или явно исключает в списке excluded).", "0..*", "0..*", "optional", context="aggregation"),
    rel("REL-048", "ADM-010", "ADM-007", "aggregation_for_pool", "Агрегат рассчитан для пула.", "0..1", "0..*", "optional", context="aggregation"),
    rel("REL-049", "ADM-012", "ADM-001", "rule_set_in_campaign", "Правило требований действует в кампании.", "1", "0..*", "mandatory", context="requirements"),
    rel("REL-050", "ADM-012", "ORG-001", "rule_set_owner_organization", "Организация-владелец правила требований.", "1", "0..*", "mandatory", context="requirements"),
    rel("REL-051", "ADM-012", "ADM-003", "rule_set_applies_to_offering", "Правило применяется к предложению.", "0..*", "0..*", "optional", context="requirements"),
    rel("REL-052", "ADM-012", "PRG-004", "rule_set_applies_to_direction", "Правило применяется к направлению.", "0..*", "0..*", "optional", context="requirements"),
    rel("REL-053", "ADM-012", "ADM-006", "rule_set_applies_to_category", "Правило применяется к категории поступающего.", "0..1", "0..*", "optional", context="requirements"),
    rel("REL-054", "ADM-012", "ADM-013", "rule_set_root_node", "Правило имеет ровно один корневой узел.", "1", "1", "mandatory", context="requirements", constraints="INV-ADM-003"),
    rel("REL-055", "ADM-013", "ADM-013", "requirement_parent", "Родительский узел дерева требований.", "0..1", "0..*", "optional", context="requirements", constraints="INV-ADM-003"),
    rel("REL-056", "ADM-013", "ADM-011", "requirement_exam", "Листовой узел ссылается на испытание.", "0..1", "0..*", "optional", context="requirements"),
    rel("REL-057", "ADM-014", "ADM-012", "exception_in_rule_set", "Исключение принадлежит базовому правилу.", "1", "0..*", "mandatory", context="requirements"),
    rel("REL-058", "ADM-014", "ADM-013", "exception_target_node", "Исключение точечно изменяет узел (если применимо).", "0..1", "0..*", "optional", context="requirements"),
    rel("REL-059", "ADM-014", "ADM-006", "exception_applicant_category", "Исключение применяется к категории.", "1", "0..*", "mandatory", context="requirements"),
    rel("REL-060", "ADM-015", "ADM-001", "achievement_rule_in_campaign", "Правило индивидуального достижения действует в кампании.", "1", "0..*", "mandatory", context="requirements"),
    rel("REL-061", "ADM-016", "ADM-012", "fact_for_rule_set", "Факт относится к версии правила.", "1", "0..*", "mandatory", context="requirements"),
    rel("REL-062", "ADM-016", "ADM-013", "fact_condition_node", "Факт проверяет конкретное условие.", "1", "0..*", "mandatory", context="requirements"),
    rel("REL-063", "ADM-017", "ADM-012", "result_of_rule_set", "Результат получен применением версии правила.", "1", "0..*", "mandatory", context="requirements"),
    rel("REL-064", "ADM-017", "ADM-016", "result_uses_fact", "Результат использует факты.", "1..*", "0..*", "mandatory", context="requirements"),
    rel("REL-065", "ADM-017", "ADM-014", "result_applies_exception", "Результат применяет исключения.", "0..*", "0..*", "optional", context="requirements"),
    rel("REL-066", "ADM-018", "PRG-004", "tuition_for_direction", "Стоимость относится к направлению.", "0..1", "0..*", "optional", context="tuition"),
    rel("REL-067", "ADM-018", "PRG-007", "tuition_for_implementation", "Стоимость относится к реализации.", "0..1", "0..*", "optional", context="tuition"),
    rel("REL-068", "ADM-018", "ADM-003", "tuition_for_offering", "Стоимость относится к предложению.", "0..1", "0..*", "optional", context="tuition"),
    rel("REL-069", "ADM-019", "ADM-001", "statistic_for_campaign", "Статистика относится к кампании.", "1", "0..*", "mandatory", context="statistics"),
    rel("REL-070", "ADM-019", "PRG-004", "statistic_for_direction", "Статистика относится к направлению.", "1", "0..*", "mandatory", context="statistics"),
    rel("REL-071", "ADM-019", "PRG-005", "statistic_for_program", "Статистика относится к программе.", "0..1", "0..*", "optional", context="statistics"),
    rel("REL-072", "ADM-019", "ADM-004", "statistic_funding_type", "Статистика относится к форме финансирования.", "0..1", "0..*", "optional", context="statistics"),
    # curriculum
    rel("REL-073", "CUR-001", "PRG-005", "plan_for_program", "Учебный план предназначен для программы.", "1", "0..*", "mandatory", context="curriculum"),
    rel("REL-074", "CUR-001", "PRG-007", "plan_for_implementation", "Учебный план уточняет реализацию программы.", "0..1", "0..*", "optional", context="curriculum"),
    rel("REL-075", "CUR-002", "CUR-001", "plan_edition_of_plan", "Редакция принадлежит плану.", "1", "0..*", "mandatory", context="curriculum"),
    rel("REL-076", "CUR-002", "PRV-004", "plan_edition_document", "Редакция плана подтверждается редакцией документа.", "0..1", "0..*", "optional", context="curriculum"),
    rel("REL-077", "CUR-003", "PRG-007", "cohort_for_implementation", "Когорта/год набора относится к реализации.", "1", "0..*", "mandatory", context="curriculum"),
    rel("REL-078", "CUR-003", "CUR-002", "cohort_uses_plan_edition", "Когорта использует редакцию плана.", "0..1", "0..*", "optional", context="curriculum"),
    rel("REL-079", "CUR-004", "CUR-002", "block_in_plan_edition", "Блок входит в редакцию плана.", "1", "0..*", "mandatory", context="curriculum"),
    rel("REL-080", "CUR-004", "CUR-004", "block_parent", "Вложенный блок плана.", "0..1", "0..*", "optional", context="curriculum"),
    rel("REL-081", "CUR-005", "CUR-006", "discipline_has_content", "Дисциплина имеет версии содержания.", "0..*", "1..*", "optional", context="curriculum"),
    rel("REL-082", "CUR-007", "CUR-002", "item_in_plan_edition", "Экземпляр входит в редакцию плана.", "1", "0..*", "mandatory", context="curriculum"),
    rel("REL-083", "CUR-007", "CUR-004", "item_in_block", "Экземпляр входит в блок.", "0..1", "0..*", "optional", context="curriculum"),
    rel("REL-084", "CUR-007", "CUR-005", "item_discipline", "Экземпляр ссылается на дисциплину (если это дисциплина/модуль).", "0..1", "0..*", "optional", context="curriculum"),
    rel("REL-085", "CUR-007", "CUR-006", "item_content", "Экземпляр использует версию содержания.", "0..1", "0..*", "optional", context="curriculum"),
    rel("REL-086", "CUR-007", "CUR-008", "item_assessment", "Экземпляр имеет формы контроля (может быть несколько).", "1..*", "0..*", "mandatory", context="curriculum"),
    rel("REL-087", "CUR-007", "ORG-003", "item_delivering_unit", "Кафедра/подразделение-исполнитель экземпляра.", "0..1", "0..*", "optional", context="curriculum"),
    rel("REL-088", "CUR-007", "CUR-009", "item_elective_group", "Экземпляр входит в группу выбора.", "0..1", "0..*", "optional", context="curriculum"),
    rel("REL-089", "CUR-009", "CUR-002", "elective_group_in_plan_edition", "Группа выбора входит в редакцию плана.", "1", "0..*", "mandatory", context="curriculum"),
    rel("REL-090", "CUR-009", "CUR-007", "elective_option", "Экземпляр является вариантом выбора.", "2..*", "0..*", "mandatory", context="curriculum"),
    rel("REL-091", "CUR-010", "CUR-003", "trajectory_for_cohort", "Траектория относится к когорте.", "1", "0..*", "mandatory", context="curriculum"),
    rel("REL-092", "CUR-010", "CUR-002", "trajectory_uses_plan_edition", "Траектория использует редакцию плана.", "1", "0..*", "mandatory", context="curriculum"),
    rel("REL-093", "CUR-010", "CUR-007", "trajectory_selects_item", "Траектория выбирает экземпляр плана.", "1..*", "0..*", "mandatory", context="curriculum"),
    rel("REL-094", "CUR-011", "PRG-005", "resource_for_program", "Ресурс связан с программой.", "0..*", "0..*", "optional", context="resource"),
    rel("REL-095", "CUR-011", "CUR-005", "resource_for_discipline", "Ресурс связан с дисциплиной.", "0..*", "0..*", "optional", context="resource"),
    rel("REL-096", "CUR-011", "ORG-001", "resource_owner", "Организация-владелец ресурса.", "0..1", "0..*", "optional", context="resource"),
    # classification
    rel("REL-097", "CLS-002", "CLS-001", "version_of_taxonomy", "Версия принадлежит таксономии.", "1", "0..*", "mandatory", context="classification"),
    rel("REL-098", "CLS-003", "CLS-002", "category_in_version", "Категория входит в версию таксономии.", "1", "0..*", "mandatory", context="classification"),
    rel("REL-099", "CLS-003", "CLS-003", "category_parent", "Родительская категория в той же версии.", "0..1", "0..*", "optional", context="classification", constraints="INV-CLS-002"),
    rel("REL-100", "CLS-004", "CLS-002", "classification_run_uses_version", "Запуск использует версию таксономии.", "1", "0..*", "mandatory", context="classification"),
    rel("REL-101", "CLS-005", "CLS-004", "result_from_run", "Результат получен запуском.", "1", "0..*", "mandatory", context="classification"),
    rel("REL-102", "CLS-005", "CLS-003", "classified_as_category", "Результат относит объект к категории (возможно несколько).", "1..*", "0..*", "mandatory", context="classification"),
    rel("REL-103", "CLS-005", "CUR-007", "classifies_item", "Результат классифицирует экземпляр плана.", "0..1", "0..*", "optional", context="classification"),
    rel("REL-104", "CLS-005", "CUR-006", "classifies_content", "Результат классифицирует содержание дисциплины.", "0..1", "0..*", "optional", context="classification"),
    rel("REL-105", "CLS-005", "GOV-007", "classification_review_decision", "Результат проверен/принят решением.", "0..1", "0..*", "optional", context="classification"),
    # provenance
    rel("REL-106", "PRV-002", "PRV-001", "artifact_of_source", "Артефакт получен из источника.", "1", "0..*", "mandatory", context="provenance"),
    rel("REL-107", "PRV-004", "PRV-003", "edition_of_document", "Редакция принадлежит документу.", "1", "0..*", "mandatory", context="provenance"),
    rel("REL-108", "PRV-004", "PRV-002", "edition_copy_artifact", "Артефакт является копией редакции.", "0..*", "0..*", "optional", context="provenance"),
    rel("REL-109", "PRV-004", "PRV-004", "edition_supersedes", "Редакция заменяет предыдущую.", "0..1", "0..*", "optional", context="provenance", temporal="validity_period"),
    rel("REL-110", "PRV-005", "PRV-004", "fragment_of_edition", "Фрагмент принадлежит редакции.", "1", "0..*", "mandatory", context="provenance"),
    rel("REL-111", "PRV-005", "PRV-002", "fragment_in_artifact", "Фрагмент находится в артефакте.", "0..1", "0..*", "optional", context="provenance"),
    rel("REL-112", "PRV-006", "PRV-002", "observation_from_artifact", "Наблюдение получено из артефакта.", "0..1", "0..*", "optional", context="provenance"),
    rel("REL-113", "PRV-006", "PRV-005", "observation_locator", "Наблюдение использует фрагмент/локатор.", "0..1", "0..*", "optional", context="provenance"),
    rel("REL-114", "PRV-007", "PRV-006", "claim_based_on_observation", "Утверждение основано на наблюдении.", "0..1", "0..*", "optional", context="provenance"),
    rel("REL-115", "PRV-008", "PRV-007", "evidence_for_claim", "Свидетельство относится к утверждению.", "1", "0..*", "mandatory", context="provenance"),
    rel("REL-116", "PRV-008", "PRV-005", "evidence_fragment", "Свидетельство использует фрагмент.", "0..1", "0..*", "optional", context="provenance"),
    rel("REL-117", "PRV-008", "PRV-006", "evidence_observation", "Свидетельство использует наблюдение.", "0..1", "0..*", "optional", context="provenance"),
    rel("REL-118", "PRV-009", "PRV-007", "contradiction_between_claims", "Противоречие связывает конкурирующие утверждения.", "2..*", "0..*", "mandatory", context="provenance"),
    rel("REL-119", "PRV-009", "GOV-007", "contradiction_decision", "Решение разрешает противоречие.", "0..1", "0..*", "optional", context="provenance"),
    rel("REL-120", "PRV-010", "PRV-007", "accepted_from_claim", "Принятый факт выбран из утверждений.", "1..*", "0..*", "mandatory", context="provenance"),
    rel("REL-121", "PRV-010", "GOV-007", "accepted_by_decision", "Принятый факт санкционирован редакционным решением.", "0..1", "0..*", "optional", context="provenance", constraints="INV-PRV-001"),
    rel("REL-122", "PRV-010", "PUB-001", "accepted_in_release", "Факт включён в выпуск.", "0..1", "0..*", "optional", context="publication"),
    rel("REL-123", "PRV-011", "PRV-001", "priority_for_source", "Политика приоритета применяется к источнику.", "0..*", "0..*", "optional", context="provenance"),
    rel("REL-124", "PRV-012", "PRV-007", "review_task_for_claim", "Задача разрешения относится к утверждению.", "0..1", "0..*", "optional", context="provenance"),
    rel("REL-125", "PRV-012", "PRV-009", "review_task_for_contradiction", "Задача разрешения относится к противоречию.", "0..1", "0..*", "optional", context="provenance"),
    rel("REL-126", "PRV-012", "GOV-007", "review_task_decision", "Задача разрешена решением.", "0..1", "0..*", "optional", context="provenance"),
    rel("REL-127", "PRV-003", "ORG-001", "document_issued_by_organization", "Документ выпущен образовательной организацией.", "0..1", "0..*", "optional", context="provenance"),
    rel("REL-128", "PRV-003", "ORG-002", "document_issued_by_external", "Документ выпущен внешней организацией.", "0..1", "0..*", "optional", context="provenance"),
    # identity
    rel("REL-129", "IDN-001", "ORG-001", "identity_match_organization", "Соответствие относится к организации.", "0..1", "0..*", "optional", context="identity"),
    rel("REL-130", "IDN-001", "PRG-004", "identity_match_direction", "Соответствие относится к направлению.", "0..1", "0..*", "optional", context="identity"),
    rel("REL-131", "IDN-001", "PRG-005", "identity_match_program", "Соответствие относится к программе.", "0..1", "0..*", "optional", context="identity"),
    rel("REL-132", "IDN-001", "ORG-008", "identity_match_external_id", "Соответствие использует внешний идентификатор.", "0..1", "0..*", "optional", context="identity"),
    rel("REL-133", "IDN-001", "GOV-007", "identity_match_decision", "Решение подтверждает/отклоняет соответствие.", "0..1", "0..*", "optional", context="identity"),
    rel("REL-134", "IDN-002", "IDN-001", "identity_change_based_on_match", "Изменение основано на соответствии.", "0..1", "0..*", "optional", context="identity"),
    rel("REL-135", "IDN-002", "GOV-007", "identity_change_decision", "Решение санкционирует изменение идентичности.", "1", "0..*", "mandatory", context="identity", constraints="INV-IDN-002"),
    # career
    rel("REL-136", "CAR-002", "CAR-001", "version_of_test", "Версия принадлежит тесту.", "1", "0..*", "mandatory", context="career"),
    rel("REL-137", "CAR-003", "CAR-002", "question_in_version", "Вопрос входит в версию теста.", "1", "0..*", "mandatory", context="career"),
    rel("REL-138", "CAR-004", "CAR-003", "option_of_question", "Вариант относится к вопросу.", "1", "0..*", "mandatory", context="career"),
    rel("REL-139", "CAR-005", "CAR-002", "run_uses_test_version", "Прохождение использует версию теста.", "1", "0..*", "mandatory", context="career"),
    rel("REL-140", "CAR-006", "CAR-005", "result_of_run", "Результат получен прохождением.", "1", "0..*", "mandatory", context="career"),
    rel("REL-141", "CAR-006", "CAR-007", "result_algorithm", "Результат использует версию алгоритма (если применимо).", "0..1", "0..*", "optional", context="career"),
    rel("REL-142", "CAR-008", "CAR-006", "recommendation_from_result", "Рекомендация основана на результате теста.", "1", "0..*", "mandatory", context="career"),
    rel("REL-143", "CAR-008", "CAR-007", "recommendation_algorithm", "Рекомендация использует версию алгоритма; активная — обязательно.", "1", "0..*", "optional", context="career"),
    rel("REL-144", "CAR-008", "PUB-001", "recommendation_data_release", "Рекомендация привязана к версии академических данных; активная — обязательно.", "1", "0..*", "optional", context="career", constraints="INV-CAR-001"),
    rel("REL-145", "CAR-008", "PRG-007", "recommendation_implementation", "Рекомендация относится к реализации программы; активная — обязательно.", "1", "0..*", "optional", context="career"),
    rel("REL-146", "CAR-008", "CAR-010", "recommendation_promotion", "Продвижение, отдельно связанное с рекомендацией.", "0..1", "0..*", "optional", context="career"),
    rel("REL-147", "CAR-009", "PUB-001", "saved_result_release", "Сохранённый результат привязан к выпуску; активный — обязательно, unknown/legacy выразим.", "1", "0..*", "optional", context="career", constraints="INV-CAR-002"),
    rel("REL-148", "CAR-009", "CAR-007", "saved_result_algorithm", "Сохранённый результат привязан к версии алгоритма; активный — обязательно.", "1", "0..*", "optional", context="career"),
    rel("REL-149", "CAR-009", "GOV-010", "saved_result_retention_policy", "Сохранённый результат использует политику хранения.", "1", "0..*", "mandatory", context="career"),
    rel("REL-150", "CAR-010", "PRG-005", "promotion_program", "Продвижение программы.", "0..1", "0..*", "optional", context="promotion"),
    rel("REL-151", "CAR-010", "PRG-007", "promotion_implementation", "Продвижение реализации.", "0..1", "0..*", "optional", context="promotion"),
    rel("REL-152", "CAR-010", "ADM-003", "promotion_offering", "Продвижение предложения.", "0..1", "0..*", "optional", context="promotion"),
    rel("REL-153", "CAR-011", "CAR-010", "rule_for_promotion", "Правило относится к продвижению.", "1", "0..*", "mandatory", context="promotion"),
    # governance
    rel("REL-154", "GOV-002", "GOV-003", "role_has_permission", "Роль включает право операции.", "0..*", "0..*", "optional", context="governance"),
    rel("REL-155", "GOV-001", "GOV-002", "actor_has_role", "Субъект имеет роль в области.", "0..*", "0..*", "optional", context="governance"),
    rel("REL-156", "GOV-004", "GOV-001", "proposal_author", "Автор предложения.", "1", "0..*", "mandatory", context="governance"),
    rel("REL-157", "GOV-005", "GOV-004", "revision_of_proposal", "Ревизия принадлежит предложению.", "1", "0..*", "mandatory", context="governance"),
    rel("REL-158", "GOV-006", "GOV-004", "review_of_proposal", "Проверка относится к предложению.", "1", "0..*", "mandatory", context="governance"),
    rel("REL-159", "GOV-006", "GOV-001", "reviewer", "Проверяющий субъект.", "1", "0..*", "mandatory", context="governance"),
    rel("REL-160", "GOV-007", "GOV-001", "decision_actor", "Субъект, принявший решение.", "1", "0..*", "mandatory", context="governance"),
    rel("REL-161", "GOV-007", "GOV-004", "decision_on_proposal", "Решение по предложению (если применимо).", "0..1", "0..*", "optional", context="governance"),
    rel("REL-162", "GOV-008", "GOV-001", "event_actor", "Субъект/сессия события.", "0..1", "0..*", "optional", context="governance"),
    rel("REL-163", "GOV-009", "PUB-001", "metric_source_release", "Показатель рассчитан из выпуска.", "0..1", "0..*", "optional", context="governance"),
    rel("REL-164", "GOV-010", "CAR-009", "retention_for_saved_result", "Политика применяется к сохранённым результатам.", "0..*", "0..*", "optional", context="governance"),
    # publication
    rel("REL-165", "PUB-001", "ORG-001", "release_scope_organization", "Выпуск относится к организации/области.", "0..1", "0..*", "optional", context="publication"),
    rel("REL-166", "PUB-002", "PUB-001", "activation_of_release", "Активация относится к выпуску.", "1", "0..*", "mandatory", context="publication"),
    rel("REL-167", "PUB-003", "PUB-001", "publication_of_release", "Публикация выпуска на канале.", "0..1", "0..*", "optional", context="publication"),
    rel("REL-168", "PUB-003", "PRV-010", "publication_of_fact", "Публикация принятого факта.", "0..1", "0..*", "optional", context="publication"),
    rel("REL-169", "PUB-003", "GOV-007", "publication_by_decision", "Публикация на основании решения.", "0..1", "0..*", "optional", context="publication"),
    # extensibility
    rel("REL-170", "EXT-002", "EXT-001", "value_in_vocabulary", "Значение принадлежит справочнику/версии.", "1", "0..*", "mandatory", context="extension"),
    rel("REL-171", "EXT-002", "EXT-002", "value_parent", "Родительское значение в иерархии.", "0..1", "0..*", "optional", context="extension"),
    rel("REL-172", "EXT-003", "EXT-001", "extension_uses_vocabulary", "Расширение использует справочник (если применимо).", "0..1", "0..*", "optional", context="extension"),
    rel("REL-173", "EVT-001", "ORG-001", "event_organization", "Мероприятие проводит организация.", "1", "0..*", "mandatory", context="events"),
    rel("REL-174", "EVT-001", "PRG-005", "event_program", "Мероприятие связано с программой.", "0..*", "0..*", "optional", context="events"),
    rel("REL-175", "EVT-001", "ORG-006", "event_campus", "Мероприятие проходит в кампусе.", "0..1", "0..*", "optional", context="events"),
    rel("REL-176", "ADM-020", "ADM-007", "participation_pool", "Участие относится к конкурсному пулу.", "1", "0..*", "mandatory", context="admission"),
    rel("REL-177", "ADM-020", "ADM-003", "participation_offering", "Участие относится к предложению приёма.", "1", "0..*", "mandatory", context="admission"),
    rel("REL-178", "PRV-010", "PRV-011", "accepted_by_policy", "Принятый факт санкционирован политикой/правилом (альтернатива редакционному решению).", "0..1", "0..*", "optional", context="provenance", constraints="INV-PRV-001"),
    rel("REL-179", "PRG-006", "PRG-007", "profile_of_implementation", "Профиль/специализация связан с реализацией программы.", "0..*", "0..1", "optional", context="program"),
    rel("REL-180", "PRG-006", "ADM-003", "profile_of_offering", "Профиль/специализация связан с предложением приёма.", "0..*", "0..1", "optional", context="program"),
    rel("REL-181", "PRG-006", "CUR-001", "profile_of_plan", "Профиль/специализация связан с учебным планом.", "0..*", "0..1", "optional", context="program"),
    rel("REL-182", "ADM-015", "ADM-012", "achievement_rule_for_rule_set", "Правило достижения применяется к версии правил/дереву.", "0..*", "0..*", "optional", context="requirements"),
    rel("REL-183", "ADM-013", "ADM-015", "achievement_condition", "Узел достижения ссылается на правило достижения.", "0..1", "0..*", "optional", context="requirements"),
    rel("REL-184", "ADM-015", "ADM-006", "achievement_applicable_category", "Категория поступающих, к которой применяется правило достижения.", "0..*", "0..*", "optional", context="requirements"),
    rel("REL-185", "ADM-012", "ADM-021", "rule_applies_to_basis", "Правило требований применяется к основанию поступления.", "0..*", "0..*", "optional", context="requirements"),
    rel("REL-186", "ADM-008", "ADM-021", "allocation_basis", "Распределение мест относится к основанию поступления.", "0..*", "0..*", "optional", context="allocation"),
    rel("REL-187", "ADM-007", "ADM-021", "pool_basis", "Пул связан с основанием поступления.", "0..*", "0..*", "optional", context="admission"),
    rel("REL-188", "ORG-005", "PRG-005", "participation_program", "Организационное отношение участия/ответственности ссылается на программу.", "0..1", "0..*", "optional", context="organization"),
    rel("REL-189", "ORG-005", "PRG-007", "participation_implementation", "Организационное отношение участия/ответственности ссылается на реализацию программы.", "0..1", "0..*", "optional", context="organization"),
    rel("REL-190", "PRG-008", "PRG-005", "program_relation_source", "Исходная программа отношения.", "1", "0..*", "mandatory", context="program_relation"),
    rel("REL-191", "PRG-008", "PRG-005", "program_relation_target", "Целевая программа отношения.", "1", "0..*", "mandatory", context="program_relation"),
]
