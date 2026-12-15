# -*- coding: utf-8 -*-
"""Build static Stage 02 fixtures from public product/research evidence.

Real-university slices use values quoted in evidence-register.csv.  Missing
values are represented as explicit unknown/not_stated, never invented as zero.
Synthetic edge cases are labelled as synthetic.
"""
from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REL = "2026-12-15T00:00:00+00:00"


def E(eid, iid, props, **top):
    d = {"entity_id": eid, "instance_id": iid, "properties": props, "recorded_at": REL}
    d.update(top)
    return d


def R(rid, sid, tid, **top):
    d = {"relationship_id": rid, "source_id": sid, "target_id": tid}
    d.update(top)
    return d


def common_refs():
    return [
        E("ORG-001", "org:bmstu", {"official_name": "Московский государственный технический университет имени Н.Э. Баумана (национальный исследовательский университет)", "organization_kind": "university", "status": "active", "official_site": "https://bmstu.ru", "registration_identifiers": []}, valid_from="2020-01-01"),
        E("PRG-001", "level:bachelor", {"code": "bachelor", "name": "Бакалавриат", "ordinal": 1, "definition": "Уровень высшего образования, подтверждаемый дипломом бакалавра."}),
        E("ORG-004", "unittype:department", {"code": "department", "name": "Кафедра", "definition": "Базовое учебно-научное подразделение, закрепляющее дисциплины."}),
        E("ORG-003", "unit:bmstu:iu9", {"name": "Теоретическая информатика и компьютерные технологии", "unit_type_id": "unittype:department", "official_code": "ИУ9", "status": "active", "description": "Кафедра ИУ9 МГТУ им. Н.Э. Баумана."}, valid_from="2020-01-01"),
        E("ORG-006", "campus:bmstu:head", {"name": "Головной кампус МГТУ в Москве", "address": "г. Москва, ул. 2-я Бауманская, дом 5, стр. 1", "city": "Москва", "region": "Москва", "status": "active"}, valid_from="2020-01-01"),
        R("REL-001", "org:bmstu", "unit:bmstu:iu9"),
        R("REL-002", "unit:bmstu:iu9", "unittype:department"),
        R("REL-008", "org:bmstu", "campus:bmstu:head"),
        E("PRG-004", "direction:bmstu:01.03.02", {"organization_ref": "org:bmstu", "level_ref": "level:bachelor", "official_code": "01.03.02", "name": "Прикладная математика и информатика", "status": "active"}, valid_from="2020-01-01"),
        R("REL-018", "direction:bmstu:01.03.02", "org:bmstu"),
        R("REL-020", "direction:bmstu:01.03.02", "level:bachelor"),
        E("PRG-005", "program:bmstu:01.03.02-01", {"owning_organizations": ["org:bmstu"], "direction_ref": "direction:bmstu:01.03.02", "name": "Математические методы генерации и анализа эффективного программного кода", "program_kind": "main", "status": "active", "first_admission_year": 2026}, valid_from="2020-01-01"),
        R("REL-021", "program:bmstu:01.03.02-01", "direction:bmstu:01.03.02"),
        R("REL-022", "program:bmstu:01.03.02-01", "org:bmstu"),
        E("PRG-007", "implementation:bmstu:01.03.02-01:2026:full", {"program_ref": "program:bmstu:01.03.02-01", "study_form": "очная", "language": "ru", "duration": 72, "campus_refs": ["campus:bmstu:head"], "delivering_units": ["unit:bmstu:iu9"], "status": "active"}, valid_from="2026-01-01"),
        R("REL-024", "implementation:bmstu:01.03.02-01:2026:full", "program:bmstu:01.03.02-01"),
        R("REL-025", "implementation:bmstu:01.03.02-01:2026:full", "campus:bmstu:head"),
        R("REL-026", "implementation:bmstu:01.03.02-01:2026:full", "unit:bmstu:iu9"),
    ]


def bmstu_slice():
    ents = common_refs() + [
        E("ORG-003", "unit:bmstu:l2", {"name": "Кафедра Л2 (обозначение из плана)", "unit_type_id": "unittype:department", "official_code": "Л2", "status": "active", "description": "Кафедра, указанная в строке плана как chair=Л2."}, valid_from="2020-01-01"),
        R("REL-001", "org:bmstu", "unit:bmstu:l2"),
        R("REL-002", "unit:bmstu:l2", "unittype:department"),
        E("ADM-001", "campaign:bmstu:2026", {"organization_ref": "org:bmstu", "admission_year": 2026, "campaign_kind": "main", "education_level_ref": "level:bachelor", "title": "Приёмная кампания МГТУ 2026", "status": "active"}, valid_from="2026-01-01", valid_to="2026-12-31"),
        R("REL-030", "campaign:bmstu:2026", "org:bmstu"),
        E("ADM-004", "funding:budget", {"code": "budget", "name": "Бюджетное финансирование", "description": "Места, финансируемые из бюджета."}),
        E("ADM-005", "quota:targeted", {"code": "targeted", "name": "Целевая квота", "scope_kind": "campaign", "description": "Приём на целевое обучение по договору с организацией-заказчиком."}),
        E("ADM-006", "category:general", {"code": "general", "name": "Общая категория поступающих", "description": "Поступающие без специальных квот/условий.", "sensitive": False}),
        E("ADM-002", "event:bmstu:2026:submission", {"campaign_ref": "campaign:bmstu:2026", "event_code": "submission", "label": "Приём документов", "stage_kind": "submission", "time_value": {"unknown": True}}),
        R("REL-031", "event:bmstu:2026:submission", "campaign:bmstu:2026"),
        E("ORG-002", "external:gnias", {"legal_name": "ФАУ «Государственный научно-исследовательский институт авиационных систем»", "inn": "7714482225", "organization_role": ["target_customer"], "status": "active"}),
        E("ADM-003", "offering:bmstu:2026:01.03.02:01", {"campaign_ref": "campaign:bmstu:2026", "implementation_ref": "implementation:bmstu:01.03.02-01:2026:full", "direction_ref": "direction:bmstu:01.03.02", "program_ref": "program:bmstu:01.03.02-01", "department_ref": "unit:bmstu:iu9", "study_form": "очная", "language": "ru", "campus_ref": "campus:bmstu:head", "status": "active", "source_locator": "app8.1 p1 t1 r2"}, valid_from="2026-01-01", valid_to="2026-12-31"),
        R("REL-032", "offering:bmstu:2026:01.03.02:01", "campaign:bmstu:2026"),
        R("REL-033", "offering:bmstu:2026:01.03.02:01", "implementation:bmstu:01.03.02-01:2026:full"),
        R("REL-034", "offering:bmstu:2026:01.03.02:01", "direction:bmstu:01.03.02"),
        R("REL-035", "offering:bmstu:2026:01.03.02:01", "unit:bmstu:iu9"),
        E("ADM-007", "pool:bmstu:2026:target:app8.3:p3:t1:r14", {"campaign_ref": "campaign:bmstu:2026", "scope_level": "direction_and_target_organization", "funding_type_ref": "funding:budget", "quota_type_ref": "quota:targeted", "target_organization_ref": "external:gnias", "status": "open"}, valid_from="2026-01-01"),
        R("REL-036", "pool:bmstu:2026:target:app8.3:p3:t1:r14", "campaign:bmstu:2026"),
        R("REL-037", "pool:bmstu:2026:target:app8.3:p3:t1:r14", "funding:budget"),
        R("REL-038", "pool:bmstu:2026:target:app8.3:p3:t1:r14", "quota:targeted"),
        R("REL-039", "pool:bmstu:2026:target:app8.3:p3:t1:r14", "external:gnias"),
        E("ADM-020", "participation:bmstu:2026:target:p3:r14", {"pool_ref": "pool:bmstu:2026:target:app8.3:p3:t1:r14", "offering_ref": "offering:bmstu:2026:01.03.02:01", "relation_type": "competes_in_pool", "source_locator": "app8.3 p3 t1 r14", "status": "active", "valid_period": {"start": "2026-01-01", "end": "2027-01-01"}}),
        R("REL-176", "participation:bmstu:2026:target:p3:r14", "pool:bmstu:2026:target:app8.3:p3:t1:r14"),
        R("REL-177", "participation:bmstu:2026:target:p3:r14", "offering:bmstu:2026:01.03.02:01"),
        E("ADM-008", "allocation:bmstu:2026:target:r14", {"quantity": 4, "quantity_semantics": "official_asserted", "seat_semantics": "pool_capacity", "distribution_kind": "shared_pool", "target_scope_type": "pool", "target_refs": ["pool:bmstu:2026:target:app8.3:p3:t1:r14"], "beneficiary_refs": ["offering:bmstu:2026:01.03.02:01"], "campaign_ref": "campaign:bmstu:2026", "funding_type_ref": "funding:budget", "quota_type_ref": "quota:targeted", "status": "accepted", "valid_period": {"start": "2026-01-01", "end": "2027-01-01"}, "observed_at": REL}, valid_from="2026-01-01", valid_to="2027-01-01"),
        R("REL-040", "allocation:bmstu:2026:target:r14", "pool:bmstu:2026:target:app8.3:p3:t1:r14"),
        E("ADM-018", "tuition:bmstu:01.03.02:2026-2027", {"subject_scope": ["direction:bmstu:01.03.02"], "amount": {"amount": 699000, "currency": "RUB"}, "academic_year_label": "2026/2027", "study_form": "очная", "status": "accepted", "valid_period": {"start": "2026-09-01", "end": "2027-09-01"}, "observed_at": REL}, valid_from="2026-09-01", valid_to="2027-09-01"),
        E("PRG-006", "profile:bmstu:01.03.02-01", {"program_ref": "program:bmstu:01.03.02-01", "name": "Математические методы генерации и анализа эффективного программного кода", "profile_code": "01.03.02-01", "profile_kind": "profile", "status": "active"}),
        R("REL-023", "profile:bmstu:01.03.02-01", "program:bmstu:01.03.02-01"),
        R("REL-179", "profile:bmstu:01.03.02-01", "implementation:bmstu:01.03.02-01:2026:full"),
        R("REL-180", "profile:bmstu:01.03.02-01", "offering:bmstu:2026:01.03.02:01"),
        E("CUR-001", "plan:bmstu:01.03.02-01:2026", {"program_ref": "program:bmstu:01.03.02-01", "profile_ref": "profile:bmstu:01.03.02-01", "title": "Учебный план 01.03.02-01, набор 2026", "status": "parsed"}),
        R("REL-073", "plan:bmstu:01.03.02-01:2026", "program:bmstu:01.03.02-01"),
        R("REL-181", "profile:bmstu:01.03.02-01", "plan:bmstu:01.03.02-01:2026"),
        E("CUR-002", "plan-edition:bmstu:01.03.02-01:2026:1", {"plan_ref": "plan:bmstu:01.03.02-01:2026", "effective_period": {"unknown": True}, "applicability_year": 2026, "status": "active"}),
        R("REL-075", "plan-edition:bmstu:01.03.02-01:2026:1", "plan:bmstu:01.03.02-01:2026"),
        E("CUR-005", "discipline:foreign-language", {"canonical_name": "Иностранный язык", "discipline_kind": "discipline", "identity_basis": "Внутренний ID + решение о содержании; название не является идентификатором.", "status": "active"}),
        E("CUR-008", "assessment:pass", {"code": "pass", "name": "Зачёт", "assessment_kind": "pass"}),
        E("CUR-008", "assessment:exam", {"code": "exam", "name": "Экзамен", "assessment_kind": "exam"}),
    ]
    for sem, course in [(1, 1), (2, 1), (3, 2), (4, 2), (5, 3), (6, 3)]:
        iid = f"item:bmstu:01.03.02-01:2026:foreign-language:{sem}"
        assessment = "assessment:exam" if sem == 6 else "assessment:pass"
        ents.append(E("CUR-007", iid, {
            "plan_edition_ref": "plan-edition:bmstu:01.03.02-01:2026:1",
            "discipline_ref": "discipline:foreign-language",
            "component_kind": "discipline",
            "semester": sem,
            "course": course,
            "credits": 2,
            "workload": {"audited_hours": 204, "audited_hours_semester": 34, "self_study_hours": 38, "total_self_study_hours": 228, "total_hours": 432},
            "assessment_forms": [assessment],
            "delivering_unit_ref": "unit:bmstu:l2",
            "ordinal": sem,
            "identity_status": "unique",
        }))
        ents += [
            R("REL-082", iid, "plan-edition:bmstu:01.03.02-01:2026:1"),
            R("REL-084", iid, "discipline:foreign-language"),
            R("REL-086", iid, assessment),
            R("REL-087", iid, "unit:bmstu:l2"),
        ]
    return {"fixture_id": "real-bmstu-slice", "synthetic": False, "source": "EV-004/EV-007/EV-009 (public bundle 70d780f); plan items and pool p3:t1:r14 checked against curriculum_items/competition_pools", "context": {"release_id": "release:bmstu:2026"}, "entities": ents, "relationships": []}


def itmo_slice():
    e = [
        E("ORG-001", "org:itmo", {"official_name": "Университет ИТМО", "organization_kind": "university", "status": "active", "official_site": "https://itmo.ru"}, valid_from="2020-01-01"),
        E("ORG-004", "unittype:mega_faculty", {"code": "mega_faculty", "name": "Мегафакультет", "definition": "Крупное объединение факультетов/институтов в структуре ИТМО.", "allowed_parent_types": []}),
        E("ORG-004", "unittype:faculty", {"code": "faculty", "name": "Факультет", "definition": "Учебно-научное подразделение, входящее в мегафакультет.", "allowed_parent_types": ["mega_faculty"]}),
        E("ORG-004", "unittype:institute", {"code": "institute", "name": "Институт", "definition": "Учебно-научное подразделение ИТМО.", "allowed_parent_types": ["mega_faculty"]}),
        E("ORG-003", "unit:itmo:ktiu", {"name": "Мегафакультет компьютерных технологий и управления", "unit_type_id": "unittype:mega_faculty", "status": "active"}),
        E("ORG-003", "unit:itmo:cs", {"name": "Факультет программной инженерии и компьютерной техники", "unit_type_id": "unittype:faculty", "status": "active"}),
        E("ORG-003", "unit:itmo:iai", {"name": "Институт искусственного интеллекта", "unit_type_id": "unittype:institute", "status": "active"}),
        E("ORG-006", "campus:itmo:kronverksky", {"name": "Кампус на Кронверкском", "address": "197101, г. Санкт-Петербург, Кронверкский проспект, д. 49, литер А", "city": "Санкт-Петербург", "region": "Санкт-Петербург", "status": "active"}),
        E("ORG-006", "campus:itmo:birzhevaya", {"name": "Площадка на Биржевой линии", "address": "г. Санкт-Петербург, Биржевая линия, д. 14-16", "city": "Санкт-Петербург", "region": "Санкт-Петербург", "status": "active"}),
        R("REL-001", "org:itmo", "unit:itmo:ktiu"),
        R("REL-001", "org:itmo", "unit:itmo:cs"),
        R("REL-001", "org:itmo", "unit:itmo:iai"),
        R("REL-002", "unit:itmo:ktiu", "unittype:mega_faculty"),
        R("REL-002", "unit:itmo:cs", "unittype:faculty"),
        R("REL-002", "unit:itmo:iai", "unittype:institute"),
        R("REL-008", "org:itmo", "campus:itmo:kronverksky"),
        R("REL-008", "org:itmo", "campus:itmo:birzhevaya"),
        E("ORG-005", "orgrel:itmo:cs-in-ktiu", {"relation_kind": "administrative_subordination", "from_unit_id": "unit:itmo:cs", "to_unit_id": "unit:itmo:ktiu", "valid_period": {"start": "2020-01-01", "end": None}, "verification_status": "verified"}, valid_from="2020-01-01"),
        R("REL-004", "orgrel:itmo:cs-in-ktiu", "unit:itmo:cs"),
        R("REL-006", "orgrel:itmo:cs-in-ktiu", "unit:itmo:ktiu"),
        E("ORG-005", "orgrel:itmo:iai-in-ktiu", {"relation_kind": "administrative_subordination", "from_unit_id": "unit:itmo:iai", "to_unit_id": "unit:itmo:ktiu", "valid_period": {"start": "2020-01-01", "end": None}, "verification_status": "verified"}, valid_from="2020-01-01"),
        R("REL-004", "orgrel:itmo:iai-in-ktiu", "unit:itmo:iai"),
        R("REL-006", "orgrel:itmo:iai-in-ktiu", "unit:itmo:ktiu"),
        R("REL-007", "unit:itmo:cs", "campus:itmo:kronverksky"),
        R("REL-007", "unit:itmo:iai", "campus:itmo:birzhevaya"),
        E("PRG-001", "level:bachelor", {"code": "bachelor", "name": "Бакалавриат", "ordinal": 1, "definition": "Уровень высшего образования — бакалавриат."}),
        E("PRG-004", "direction:itmo:01.03.02", {"organization_ref": "org:itmo", "level_ref": "level:bachelor", "official_code": "01.03.02", "name": "Прикладная математика и информатика", "status": "active"}, valid_from="2020-01-01"),
        R("REL-018", "direction:itmo:01.03.02", "org:itmo"),
        R("REL-020", "direction:itmo:01.03.02", "level:bachelor"),
        E("PRG-005", "program:itmo:ai360", {"owning_organizations": ["org:itmo"], "direction_ref": "direction:itmo:01.03.02", "name": "AI360: ML Native", "program_kind": "main", "status": "active"}, valid_from="2020-01-01"),
        R("REL-021", "program:itmo:ai360", "direction:itmo:01.03.02"),
        R("REL-022", "program:itmo:ai360", "org:itmo"),
        E("PRG-005", "program:itmo:computer-tech", {"owning_organizations": ["org:itmo"], "direction_ref": "direction:itmo:01.03.02", "name": "Компьютерные технологии", "program_kind": "main", "status": "active"}, valid_from="2020-01-01"),
        R("REL-021", "program:itmo:computer-tech", "direction:itmo:01.03.02"),
        R("REL-022", "program:itmo:computer-tech", "org:itmo"),
        # Expanded real ITMO evidence (EV-027/EV-028): official AI360 program
        # page + official curriculum spreadsheet linked from it.  Only stated
        # facts are asserted; credits/control forms are absent in the source
        # and represented as explicit unknown, not invented.
        E("PRG-007", "implementation:itmo:ai360:full", {"program_ref": "program:itmo:ai360", "study_form": "очная", "language": "ru", "duration": 48, "status": "active"}, valid_from="2026-01-01"),
        R("REL-024", "implementation:itmo:ai360:full", "program:itmo:ai360"),
        E("CUR-001", "plan:itmo:ai360:2026", {"program_ref": "program:itmo:ai360", "implementation_ref": "implementation:itmo:ai360:full", "title": "Учебный план AI360: ML Native (официальная таблица программы, 8 семестров)", "status": "parsed"}),
        R("REL-073", "plan:itmo:ai360:2026", "program:itmo:ai360"),
        R("REL-074", "plan:itmo:ai360:2026", "implementation:itmo:ai360:full"),
        E("CUR-002", "plan-edition:itmo:ai360:official-sheet", {"plan_ref": "plan:itmo:ai360:2026", "effective_period": {"unknown": True}, "status": "active"}),
        R("REL-075", "plan-edition:itmo:ai360:official-sheet", "plan:itmo:ai360:2026"),
    ]
    itmo_disciplines = [
        ("discipline:itmo:linear-algebra-1", "Линейная алгебра - 1", "discipline", "semester 1"),
        ("discipline:itmo:linear-algebra-2", "Линейная алгебра - 2", "discipline", "semester 2"),
        ("discipline:itmo:machine-learning-1", "Машинное обучение - 1", "discipline", "semester 3"),
        ("discipline:itmo:mlops-project-cycle", "MLOps: проектный цикл", "discipline", "semester 6"),
        ("discipline:itmo:preddiplomnaya-practice", "Преддипломная практика", "practice", "semester 8"),
    ]
    for did, name, kind, _ in itmo_disciplines:
        e.append(E("CUR-005", did, {"canonical_name": name, "discipline_kind": kind,
                                     "identity_basis": "Internal slice ID; a Google Sheets cell name is not an identity key.",
                                     "status": "active"}))
    for ordinal, (did, name, kind, sem) in enumerate(itmo_disciplines, start=1):
        sem_num = int(sem.split()[1])
        iid = f"item:itmo:ai360:{ordinal}"
        e.append(E("CUR-007", iid, {
            "plan_edition_ref": "plan-edition:itmo:ai360:official-sheet",
            "discipline_ref": did,
            "component_kind": "practice" if kind == "practice" else "discipline",
            "semester": sem_num,
            "assessment_forms": {"status": "unknown"},
            "ordinal": ordinal,
            "identity_status": "unique",
        }))
        e += [
            R("REL-082", iid, "plan-edition:itmo:ai360:official-sheet"),
            R("REL-084", iid, did),
        ]
    return {"fixture_id": "real-itmo-slice", "synthetic": False, "source": "EV-010/EV-011/EV-027/EV-028 (official ITMO pages and official curriculum spreadsheet, retrieved 2026-12-15); credits/assessment forms/version label are not present in the spreadsheet and are represented as explicit unknown/absent, not invented", "context": {}, "entities": e, "relationships": []}


def urfu_slice():
    e = [
        E("ORG-001", "org:urfu", {"official_name": "Уральский федеральный университет имени первого Президента России Б.Н. Ельцина", "organization_kind": "university", "status": "active", "official_site": "https://urfu.ru"}, valid_from="2020-01-01"),
        E("ORG-004", "unittype:institute", {"code": "institute", "name": "Институт", "definition": "Крупное учебно-научное подразделение; может также быть названием филиала.", "allowed_parent_types": []}),
        E("ORG-003", "unit:urfu:iem", {"name": "Институт естественных наук и математики", "unit_type_id": "unittype:institute", "branch_status": "main_unit", "status": "active"}),
        E("ORG-003", "unit:urfu:nti", {"name": "Нижнетагильский технологический институт (филиал) УрФУ", "unit_type_id": "unittype:institute", "branch_status": "branch", "status": "active"}),
        E("ORG-003", "unit:urfu:ki", {"name": "Политехнический институт (филиал) в г. Каменске-Уральском", "unit_type_id": "unittype:institute", "branch_status": "branch", "status": "active"}),
        E("ORG-006", "campus:urfu:novokolcovsky", {"name": "Новый кампус УрФУ в Новокольцовском", "city": "Екатеринбург", "region": "Свердловская область", "status": "active"}, valid_from="2024-01-01"),
        E("ORG-006", "campus:urfu:nizhny-tagil", {"name": "Площадка филиала в Нижнем Тагиле", "address": "г. Нижний Тагил, ул. Красногвардейская, 59", "city": "Нижний Тагил", "region": "Свердловская область", "status": "active"}),
        R("REL-001", "org:urfu", "unit:urfu:iem"),
        R("REL-001", "org:urfu", "unit:urfu:nti"),
        R("REL-001", "org:urfu", "unit:urfu:ki"),
        R("REL-002", "unit:urfu:iem", "unittype:institute"),
        R("REL-002", "unit:urfu:nti", "unittype:institute"),
        R("REL-002", "unit:urfu:ki", "unittype:institute"),
        R("REL-008", "org:urfu", "campus:urfu:novokolcovsky"),
        E("ORG-005", "orgrel:urfu:nti-branch", {"relation_kind": "administrative_subordination", "from_unit_id": "unit:urfu:nti", "to_organization_id": "org:urfu", "valid_period": {"start": "2020-01-01", "end": None}, "verification_status": "verified"}, valid_from="2020-01-01"),
        R("REL-004", "orgrel:urfu:nti-branch", "unit:urfu:nti"),
        R("REL-005", "orgrel:urfu:nti-branch", "org:urfu"),
        E("ORG-005", "orgrel:urfu:nti-territorial", {"relation_kind": "territorial_affiliation", "from_unit_id": "unit:urfu:nti", "to_organization_id": "org:urfu", "valid_period": {"start": "2020-01-01", "end": None}, "verification_status": "verified"}, valid_from="2020-01-01"),
        R("REL-004", "orgrel:urfu:nti-territorial", "unit:urfu:nti"),
        R("REL-005", "orgrel:urfu:nti-territorial", "org:urfu"),
        R("REL-007", "unit:urfu:nti", "campus:urfu:nizhny-tagil"),
        E("PRG-001", "level:bachelor", {"code": "bachelor", "name": "Бакалавриат", "ordinal": 1, "definition": "Уровень бакалавриата."}),
        E("PRG-001", "level:basic_higher", {"code": "basic_higher", "name": "Базовое высшее образование", "ordinal": 1, "definition": "Уровень базового высшего образования в применимой системе 2026 года."}),
        E("PRG-004", "direction:urfu:06.03.01", {"organization_ref": "org:urfu", "level_ref": "level:bachelor", "official_code": "06.03.01", "name": "Биология", "status": "active"}, valid_from="2020-01-01"),
        R("REL-018", "direction:urfu:06.03.01", "org:urfu"),
        R("REL-020", "direction:urfu:06.03.01", "level:bachelor"),
        E("PRG-005", "program:urfu:biology:bachelor", {"owning_organizations": ["org:urfu"], "direction_ref": "direction:urfu:06.03.01", "name": "Биология", "program_kind": "main", "status": "active"}, valid_from="2020-01-01"),
        R("REL-021", "program:urfu:biology:bachelor", "direction:urfu:06.03.01"),
        R("REL-022", "program:urfu:biology:bachelor", "org:urfu"),
        E("PRG-007", "implementation:urfu:biology:bachelor:full", {"program_ref": "program:urfu:biology:bachelor", "study_form": "очная", "language": "ru", "campus_refs": ["campus:urfu:novokolcovsky"], "delivering_units": ["unit:urfu:iem"], "status": "active"}, valid_from="2026-01-01"),
        R("REL-024", "implementation:urfu:biology:bachelor:full", "program:urfu:biology:bachelor"),
        R("REL-025", "implementation:urfu:biology:bachelor:full", "campus:urfu:novokolcovsky"),
        R("REL-026", "implementation:urfu:biology:bachelor:full", "unit:urfu:iem"),
        E("PRG-004", "direction:urfu:06.03.01:basic", {"organization_ref": "org:urfu", "level_ref": "level:basic_higher", "official_code": "06.03.01", "name": "Биология", "status": "active"}, valid_from="2026-01-01"),
        R("REL-018", "direction:urfu:06.03.01:basic", "org:urfu"),
        R("REL-020", "direction:urfu:06.03.01:basic", "level:basic_higher"),
        E("PRG-005", "program:urfu:biology:basic", {"owning_organizations": ["org:urfu"], "direction_ref": "direction:urfu:06.03.01:basic", "name": "Биология", "program_kind": "main", "status": "active"}, valid_from="2026-01-01"),
        R("REL-021", "program:urfu:biology:basic", "direction:urfu:06.03.01:basic"),
        R("REL-022", "program:urfu:biology:basic", "org:urfu"),
        E("PRG-007", "implementation:urfu:biology:basic:full", {"program_ref": "program:urfu:biology:basic", "study_form": "очная", "language": "ru", "campus_refs": ["campus:urfu:novokolcovsky"], "delivering_units": ["unit:urfu:iem"], "status": "active"}, valid_from="2026-01-01"),
        R("REL-024", "implementation:urfu:biology:basic:full", "program:urfu:biology:basic"),
        R("REL-025", "implementation:urfu:biology:basic:full", "campus:urfu:novokolcovsky"),
        R("REL-026", "implementation:urfu:biology:basic:full", "unit:urfu:iem"),
        # Expanded real UrFU evidence (EV-029): official program documents page
        # (basic higher education, Biology 06.03.01) and official curriculum PDF
        # plan No 9285 version 1 approved 30.07.2026, 5 years, full-time.
        E("CUR-001", "plan:urfu:biology-basic:2026", {"program_ref": "program:urfu:biology:basic", "implementation_ref": "implementation:urfu:biology:basic:full", "title": "Учебный план 06.03.01 Биология, № 9285, версия 1, 30.07.2026", "status": "parsed"}),
        R("REL-073", "plan:urfu:biology-basic:2026", "program:urfu:biology:basic"),
        R("REL-074", "plan:urfu:biology-basic:2026", "implementation:urfu:biology:basic:full"),
        E("CUR-002", "plan-edition:urfu:biology-basic:9285-v1", {"plan_ref": "plan:urfu:biology-basic:2026", "version_label": "9285:v1", "effective_period": {"unknown": True}, "applicability_year": 2026, "status": "active"}),
        R("REL-075", "plan-edition:urfu:biology-basic:9285-v1", "plan:urfu:biology-basic:2026"),
        E("CUR-004", "block:urfu:biology-basic:disciplines", {"plan_edition_ref": "plan-edition:urfu:biology-basic:9285-v1", "block_kind": "compulsory", "name": "Дисциплины (модули)", "ordinal": 1}),
        R("REL-079", "block:urfu:biology-basic:disciplines", "plan-edition:urfu:biology-basic:9285-v1"),
    ]
    urfu_items = [
        ("discipline:urfu:foreign-language", "Иностранный язык", 144, 64, None, None, 80, 1),
        ("discipline:urfu:mathematics", "Математика", 216, 128, 64, 64, 88, 2),
        ("discipline:urfu:information-technologies", "Информационные технологии", 108, 48, 32, 16, 60, 3),
    ]
    for did, name, total, audited, lectures, practical, self_study, ordinal in urfu_items:
        e.append(E("CUR-005", did, {"canonical_name": name, "discipline_kind": "discipline",
                                     "identity_basis": "Internal slice ID; curriculum PDF row is a source locator, not identity.",
                                     "status": "active"}))
        workload = {"total_hours": total, "audited_hours": audited, "self_study_hours": self_study}
        if lectures is not None:
            workload["lecture_hours"] = lectures
        if practical is not None:
            workload["practical_hours"] = practical
        iid = f"item:urfu:biology-basic:{ordinal}"
        e.append(E("CUR-007", iid, {
            "plan_edition_ref": "plan-edition:urfu:biology-basic:9285-v1",
            "block_ref": "block:urfu:biology-basic:disciplines",
            "discipline_ref": did,
            "component_kind": "discipline",
            "workload": workload,
            "assessment_forms": {"status": "unknown"},
            "ordinal": ordinal,
            "identity_status": "unique",
        }))
        e += [
            R("REL-082", iid, "plan-edition:urfu:biology-basic:9285-v1"),
            R("REL-083", iid, "block:urfu:biology-basic:disciplines"),
            R("REL-084", iid, did),
        ]
    return {"fixture_id": "real-urfu-slice", "synthetic": False, "source": "EV-014/EV-015/EV-016/EV-017/EV-029 (official pages and official curriculum PDF 00113713, retrieved 2026-12-15); plan metadata and selected workload rows are checked against the PDF; semester/credits/control-form mapping is not asserted where PDF layout is ambiguous; program implementers/campuses remain from official program page evidence only", "context": {}, "entities": e, "relationships": []}


def places_fixture():
    def q(**kw):
        base = {"target_ids": [], "as_of": None}
        base.update(kw)
        return base
    return {
        "fixture_id": "admission-places-cases",
        "synthetic": True,
        "note": "Synthetic formal cases derived from P-04 semantics; numbers 7356/10758 are separately checked on the real bundle.",
        "cases": [
            {"id": "AP-01", "title": "Один общий пул на несколько предложений", "allocations": [
                {"id": "A1", "quantity": 100, "quantity_semantics": "official_asserted", "distribution_kind": "shared_pool", "target_scope_type": "offering", "target_refs": ["O1", "O2"], "status": "accepted"}] , "overlaps": [], "queries": [
                {"target_ids": ["O1", "O2"], "expected_status": "exact", "expected_value": 100},
                {"target_ids": ["O1"], "expected_status": "exact", "expected_value": 100}]},
            {"id": "AP-02", "title": "Отдельные пулы для каждой программы", "allocations": [
                {"id": "A1", "quantity": 60, "quantity_semantics": "official_asserted", "distribution_kind": "independent", "target_scope_type": "offering", "target_refs": ["O1"], "status": "accepted"},
                {"id": "A2", "quantity": 60, "quantity_semantics": "official_asserted", "distribution_kind": "independent", "target_scope_type": "offering", "target_refs": ["O2"], "status": "accepted"}], "overlaps": [], "queries": [
                {"target_ids": ["O1", "O2"], "expected_status": "exact", "expected_value": 120},
                {"target_ids": ["O1"], "expected_status": "exact", "expected_value": 60}]},
            {"id": "AP-03", "title": "Общий конкурс на несколько направлений", "allocations": [
                {"id": "A1", "quantity": 100, "quantity_semantics": "official_asserted", "distribution_kind": "joint_competition", "target_scope_type": "direction", "target_refs": ["D1", "D2"], "status": "accepted"}], "overlaps": [], "queries": [
                {"target_ids": ["D1", "D2"], "expected_status": "exact", "expected_value": 100}]},
            {"id": "AP-04", "title": "Частично известные места", "allocations": [
                {"id": "A1", "quantity": 50, "quantity_semantics": "official_asserted", "distribution_kind": "independent", "target_scope_type": "offering", "target_refs": ["O1"], "status": "accepted"},
                {"id": "A2", "quantity": {"status": "unknown"}, "quantity_semantics": "official_asserted", "distribution_kind": "independent", "target_scope_type": "offering", "target_refs": ["O2"], "status": "accepted"}], "overlaps": [], "queries": [
                {"target_ids": ["O1", "O2"], "expected_status": "partial_lower_bound", "expected_lower_bound": 50}]},
            {"id": "AP-05", "title": "Неизвестное пересечение", "allocations": [
                {"id": "A1", "quantity": 100, "quantity_semantics": "official_asserted", "distribution_kind": "unknown", "target_scope_type": "offering", "target_refs": ["O1", "O2"], "status": "accepted"},
                {"id": "A2", "quantity": 50, "quantity_semantics": "official_asserted", "distribution_kind": "unknown", "target_scope_type": "offering", "target_refs": ["O2", "O3"], "status": "accepted"}], "overlaps": [], "queries": [
                {"target_ids": ["O1", "O2", "O3"], "expected_status": "indeterminate", "expected_value": None}]},
            {"id": "AP-06", "title": "Изменение количества мест после публикации", "allocations": [
                {"id": "A1", "quantity": 50, "quantity_semantics": "official_asserted", "distribution_kind": "independent", "target_scope_type": "offering", "target_refs": ["O1"], "status": "accepted", "valid_from": "2026-01-01", "valid_to": "2026-09-01"},
                {"id": "A2", "quantity": 70, "quantity_semantics": "official_asserted", "distribution_kind": "independent", "target_scope_type": "offering", "target_refs": ["O1"], "status": "accepted", "valid_from": "2026-09-01", "valid_to": "2027-01-01"}], "overlaps": [], "queries": [
                {"target_ids": ["O1"], "as_of": "2026-06-01", "expected_status": "exact", "expected_value": 50},
                {"target_ids": ["O1"], "as_of": "2026-10-01", "expected_status": "exact", "expected_value": 70}]},
            {"id": "AP-07", "title": "Отдельные категории квот внутри общего итога", "allocations": [
                {"id": "TOTAL", "quantity": 100, "quantity_semantics": "total", "distribution_kind": "aggregate", "target_scope_type": "pool", "target_refs": ["P1"], "status": "accepted"},
                {"id": "Q1", "quantity": 20, "quantity_semantics": "quota_component", "distribution_kind": "child_allocation", "target_scope_type": "pool", "target_refs": ["P1"], "parent": "TOTAL", "status": "accepted"},
                {"id": "Q2", "quantity": 30, "quantity_semantics": "quota_component", "distribution_kind": "child_allocation", "target_scope_type": "pool", "target_refs": ["P1"], "parent": "TOTAL", "status": "accepted"}], "overlaps": [], "queries": [
                {"target_ids": ["P1"], "expected_status": "exact", "expected_value": 100}]},
            {"id": "AP-08", "title": "Конфликт официальных документов", "allocations": [
                {"id": "A1", "quantity": 100, "quantity_semantics": "official_asserted", "distribution_kind": "independent", "target_scope_type": "offering", "target_refs": ["O1"], "status": "accepted"},
                {"id": "A2", "quantity": 120, "quantity_semantics": "official_asserted", "distribution_kind": "independent", "target_scope_type": "offering", "target_refs": ["O1"], "status": "disputed"}], "overlaps": [], "queries": [
                {"target_ids": ["O1"], "expected_status": "exact", "expected_value": 100, "note": "disputed value is preserved but not accepted"}]},
            {"id": "AP-09", "title": "Отсутствие значения", "allocations": [
                {"id": "A1", "quantity": {"status": "unknown"}, "quantity_semantics": "official_asserted", "distribution_kind": "independent", "target_scope_type": "offering", "target_refs": ["O1"], "status": "accepted"}], "overlaps": [], "queries": [
                {"target_ids": ["O1"], "expected_status": "indeterminate", "expected_value": None}]},
            {"id": "AP-10", "title": "Нулевое количество", "allocations": [
                {"id": "A1", "quantity": 0, "quantity_semantics": "official_asserted", "distribution_kind": "independent", "target_scope_type": "offering", "target_refs": ["O1"], "status": "accepted"}], "overlaps": [], "queries": [
                {"target_ids": ["O1"], "expected_status": "exact", "expected_value": 0}]},
            {"id": "AP-11", "title": "Пересечение доказано непересекающимся", "allocations": [
                {"id": "A1", "quantity": 40, "quantity_semantics": "official_asserted", "distribution_kind": "intersecting", "target_scope_type": "offering", "target_refs": ["O1", "O2"], "status": "accepted"},
                {"id": "A2", "quantity": 30, "quantity_semantics": "official_asserted", "distribution_kind": "intersecting", "target_scope_type": "offering", "target_refs": ["O2", "O3"], "status": "accepted"}], "overlaps": [
                {"allocation_a_ref": "A1", "allocation_b_ref": "A2", "overlap_kind": "disjoint"}], "queries": [
                {"target_ids": ["O1", "O2", "O3"], "expected_status": "exact", "expected_value": 70}]},
            {"id": "AP-12", "title": "Нет распределений", "allocations": [], "overlaps": [], "queries": [
                {"target_ids": ["O9"], "expected_status": "not_applicable", "expected_value": None}]},
        ],
    }


def requirements_fixture():
    nodes = [
        {"id": "N1", "node_kind": "operator", "operator": "AND", "ordinal": 0},
        {"id": "N2", "node_kind": "exam", "exam_ref": "russian", "minimum_score": 46, "ordinal": 1, "parent_node_ref": "N1"},
        {"id": "N3", "node_kind": "exam", "exam_ref": "math", "minimum_score": 46, "ordinal": 2, "parent_node_ref": "N1"},
        {"id": "N4", "node_kind": "operator", "operator": "OR", "ordinal": 3, "parent_node_ref": "N1"},
        {"id": "N5", "node_kind": "exam", "exam_ref": "physics", "minimum_score": 46, "is_choice": True, "ordinal": 1, "parent_node_ref": "N4"},
        {"id": "N6", "node_kind": "exam", "exam_ref": "informatics", "minimum_score": 46, "is_choice": True, "ordinal": 2, "parent_node_ref": "N4"},
    ]
    for n in nodes:
        n["rule_set_ref"] = "R1"
    nodes += [
        {"id": "N7", "rule_set_ref": "R2", "node_kind": "operator", "operator": "AT_LEAST", "min_count": 3, "ordinal": 0},
        {"id": "N8", "rule_set_ref": "R2", "node_kind": "exam", "exam_ref": "russian", "minimum_score": 40, "ordinal": 1, "parent_node_ref": "N7"},
        {"id": "N9", "rule_set_ref": "R2", "node_kind": "exam", "exam_ref": "math", "minimum_score": 40, "ordinal": 2, "parent_node_ref": "N7"},
        {"id": "N10", "rule_set_ref": "R2", "node_kind": "exam", "exam_ref": "physics", "minimum_score": 40, "ordinal": 3, "parent_node_ref": "N7"},
        {"id": "N11", "rule_set_ref": "R2", "node_kind": "exam", "exam_ref": "informatics", "minimum_score": 40, "ordinal": 4, "parent_node_ref": "N7"},
    ]
    # R3 is a copy of R1's tree for the next campaign version.
    for old_id, new_id, parent in [("N1", "N12", None), ("N2", "N13", "N12"), ("N3", "N14", "N12"), ("N4", "N15", "N12"), ("N5", "N16", "N15"), ("N6", "N17", "N15")]:
        src = next(x for x in nodes if x["id"] == old_id)
        cp = dict(src)
        cp["id"] = new_id
        cp["rule_set_ref"] = "R3"
        if parent:
            cp["parent_node_ref"] = parent
        if new_id in {"N13", "N14"}:
            cp["minimum_score"] = 50
        nodes.append(cp)
    nodes.append({"id": "N18", "rule_set_ref": "R4", "node_kind": "achievement", "achievement_rule_ref": "ACH1", "ordinal": 0})
    rules = [
        {"id": "R1", "rule_set_ref": "R1", "campaign_ref": "C1", "status": "published", "valid_from": "2026-01-01", "valid_to": "2027-01-01", "root_node_ref": "N1", "scope_refs": ["D1"], "applicant_category_ref": None},
        {"id": "R4", "rule_set_ref": "R4", "campaign_ref": "C1", "status": "published", "valid_from": "2026-01-01", "valid_to": "2027-01-01", "root_node_ref": "N18", "scope_refs": ["D3"], "applicant_category_ref": None},
        {"id": "R2", "rule_set_ref": "R2", "campaign_ref": "C1", "status": "published", "valid_from": "2026-01-01", "valid_to": "2027-01-01", "root_node_ref": "N7", "scope_refs": ["D2"], "applicant_category_ref": None},
        {"id": "R3", "rule_set_ref": "R3", "campaign_ref": "C2", "status": "published", "valid_from": "2026-01-01", "valid_to": "2027-01-01", "root_node_ref": "N12", "scope_refs": ["D1"], "applicant_category_ref": None},
    ]
    cases = [
        {"id": "RQ-01", "title": "Все обязательные и одна альтернатива", "applicant": {"category": "general", "exam_scores": {"russian": 70, "math": 70, "informatics": 80}}, "rule_set": "R1", "expected_status": "eligible", "expected_eligible": True},
        {"id": "RQ-02", "title": "Альтернатива выбрана физикой", "applicant": {"category": "general", "exam_scores": {"russian": 70, "math": 70, "physics": 50, "informatics": 30}}, "rule_set": "R1", "expected_status": "eligible", "expected_eligible": True},
        {"id": "RQ-03", "title": "Обе альтернативы ниже минимума", "applicant": {"category": "general", "exam_scores": {"russian": 70, "math": 70, "physics": 40, "informatics": 40}}, "rule_set": "R1", "expected_status": "not_eligible", "expected_eligible": False},
        {"id": "RQ-04", "title": "Неизвестный обязательный результат", "applicant": {"category": "general", "exam_scores": {"russian": 70, "informatics": 80}}, "rule_set": "R1", "expected_status": "indeterminate", "expected_eligible": None},
        {"id": "RQ-05", "title": "Ниже минимального балла по обязательному", "applicant": {"category": "general", "exam_scores": {"russian": 40, "math": 70, "informatics": 80}}, "rule_set": "R1", "expected_status": "not_eligible", "expected_eligible": False},
        {"id": "RQ-06", "title": "AT_LEAST: три из четырёх", "applicant": {"category": "general", "exam_scores": {"russian": 50, "math": 50, "physics": 50}}, "rule_set": "R2", "expected_status": "eligible", "expected_eligible": True},
        {"id": "RQ-07", "title": "AT_LEAST: только два из четырёх", "applicant": {"category": "general", "exam_scores": {"russian": 50, "math": 50, "physics": 10, "informatics": 10}}, "rule_set": "R2", "expected_status": "not_eligible", "expected_eligible": False},
        {"id": "RQ-08", "title": "AT_LEAST: два известны, остальные неизвестны", "applicant": {"category": "general", "exam_scores": {"russian": 50, "math": 50}}, "rule_set": "R2", "expected_status": "indeterminate", "expected_eligible": None},
        {"id": "RQ-09", "title": "Исключение waive для олимпиадника", "applicant": {"category": "olympiad", "exam_scores": {"russian": 70, "math": 70}, "conditions": {"olympiad": True}}, "rule_set": "R1", "exceptions": [{"id": "EX1", "rule_set_ref": "R1", "exception_kind": "waive", "target_node_ref": "N4", "applicant_category_ref": "olympiad", "priority": 10, "source_ref": "EV-008", "condition_expression": {"fact": "olympiad", "equals": True}}], "expected_status": "exception_applied", "expected_eligible": True, "expected_applied": ["EX1"]},
        {"id": "RQ-10", "title": "Исключение не применяется к общей категории", "applicant": {"category": "general", "exam_scores": {"russian": 70, "math": 70}}, "rule_set": "R1", "exceptions": [{"id": "EX1", "rule_set_ref": "R1", "exception_kind": "waive", "target_node_ref": "N4", "applicant_category_ref": "olympiad", "priority": 10, "source_ref": "EV-008", "condition_expression": {"fact": "olympiad", "equals": True}}], "expected_status": "indeterminate", "expected_eligible": None, "expected_applied": []},
        {"id": "RQ-11", "title": "Исключение add_condition: условие выполнено", "applicant": {"category": "spo", "exam_scores": {"russian": 70, "math": 70, "informatics": 80}, "conditions": {"spo_diploma": True}}, "rule_set": "R1", "exceptions": [{"id": "EX2", "rule_set_ref": "R1", "exception_kind": "add_condition", "applicant_category_ref": "spo", "priority": 5, "source_ref": "EV-008", "condition_expression": {"fact": "spo_diploma", "equals": True}}], "expected_status": "exception_applied", "expected_eligible": True, "expected_applied": ["EX2"]},
        {"id": "RQ-12", "title": "Исключение add_condition: условие не выполнено", "applicant": {"category": "spo", "exam_scores": {"russian": 70, "math": 70, "informatics": 80}, "conditions": {"spo_diploma": False}}, "rule_set": "R1", "exceptions": [{"id": "EX2", "rule_set_ref": "R1", "exception_kind": "add_condition", "applicant_category_ref": "spo", "priority": 5, "source_ref": "EV-008", "condition_expression": {"fact": "spo_diploma", "equals": True}}], "expected_status": "not_eligible", "expected_eligible": False, "expected_applied": ["EX2"]},
        {"id": "RQ-13", "title": "Независимые исключения равного приоритета применяются вместе", "applicant": {"category": "general", "exam_scores": {"russian": 70, "math": 70, "informatics": 80}}, "rule_set": "R1", "exceptions": [{"id": "EX3", "rule_set_ref": "R1", "exception_kind": "lower_minimum", "target_node_ref": "N2", "applicant_category_ref": "general", "priority": 1, "source_ref": "EV-008", "new_minimum_score": 30}, {"id": "EX4", "rule_set_ref": "R1", "exception_kind": "lower_minimum", "target_node_ref": "N3", "applicant_category_ref": "general", "priority": 1, "source_ref": "EV-008", "new_minimum_score": 30}], "expected_status": "exception_applied", "expected_eligible": True, "expected_applied": ["EX3", "EX4"]},
        {"id": "RQ-14", "title": "Версия правил следующей кампании меняет результат", "applicant": {"category": "general", "exam_scores": {"russian": 48, "math": 48, "informatics": 60}}, "rule_set": "R3", "expected_status": "not_eligible", "expected_eligible": False},
        {"id": "RQ-15", "title": "Внутреннее испытание как лист дерева", "applicant": {"category": "foreign", "exam_scores": {"russian": 70, "math": 70, "informatics": 80, "internal_math": 60}}, "rule_set": "R1", "expected_status": "eligible", "expected_eligible": True},
        {"id": "RQ-16", "title": "Индивидуальное достижение как лист дерева", "applicant": {"category": "general", "achievements": {"ACH1": {"status": "met", "points": 5}}}, "rule_set": "R4", "expected_status": "eligible", "expected_eligible": True},
        {"id": "RQ-17", "title": "Индивидуальное достижение не подтверждено", "applicant": {"category": "general"}, "rule_set": "R4", "expected_status": "indeterminate", "expected_eligible": None},
    ]
    return {"fixture_id": "requirement-cases", "synthetic": True, "note": "Trees mirror the semantics observed in EV-008 but are synthetic cases.", "rule_sets": rules, "nodes": nodes, "exceptions": [], "cases": cases}


def provenance_fixture():
    e = [
        E("ORG-001", "org:x", {"official_name": "Тестовый университет", "organization_kind": "university", "status": "active"}, valid_from="2020-01-01"),
        E("ORG-004", "unittype:department", {"code": "department", "name": "Кафедра", "definition": "Подразделение."}),
        E("ORG-003", "unit:x:1", {"name": "Кафедра 1", "unit_type_id": "unittype:department", "status": "active"}),
        R("REL-001", "org:x", "unit:x:1"),
        R("REL-002", "unit:x:1", "unittype:department"),
        E("PRG-001", "level:bachelor", {"code": "bachelor", "name": "Бакалавриат", "ordinal": 1, "definition": "Уровень."}),
        E("PRG-004", "direction:x:01.03.02", {"organization_ref": "org:x", "level_ref": "level:bachelor", "official_code": "01.03.02", "name": "Прикладная математика и информатика", "status": "active"}),
        R("REL-018", "direction:x:01.03.02", "org:x"),
        R("REL-020", "direction:x:01.03.02", "level:bachelor"),
        E("PRV-001", "source:x:price", {"source_key": "x-price", "name": "Официальный прайс-лист", "source_type": "official_site", "authority_level": "official_primary", "publisher_ref": "org:x", "status": "active"}),
        E("PRV-002", "artifact:x:price:2026", {"source_ref": "source:x:price", "requested_url": "https://example.org/price.pdf", "final_url": "https://example.org/price.pdf", "fetched_at": "2026-10-02T00:00:00+00:00", "content_type": "application/pdf", "sha256": "b" * 64, "byte_size": 12345, "http_status": 200, "storage_status": "stored", "artifact_kind": "pdf"}),
        R("REL-106", "artifact:x:price:2026", "source:x:price"),
        E("PRV-003", "document:x:price", {"issuer_ref": "org:x", "title": "Стоимость обучения на 2026/2027", "document_number": "123", "document_type": "price_list", "status": "active"}),
        E("PRV-004", "edition:x:price:2026", {"document_ref": "document:x:price", "edition_label": "2026.1", "approval_date": "2026-01-20", "publication_date": "2026-01-21", "effective_period": {"start": "2026-09-01", "end": "2027-09-01"}, "status": "active", "content_digest": "c" * 64, "artifact_refs": ["artifact:x:price:2026"]}, valid_from="2026-09-01", published_at="2026-01-21T00:00:00+00:00"),
        R("REL-107", "edition:x:price:2026", "document:x:price"),
        R("REL-108", "edition:x:price:2026", "artifact:x:price:2026"),
        E("PRV-005", "fragment:x:price:row2", {"edition_ref": "edition:x:price:2026", "artifact_ref": "artifact:x:price:2026", "locator_type": "row", "locator_value": "table 1, row 2", "quoted_text": "01.03.02 699 000", "fragment_digest": "d" * 64, "availability_status": "available"}),
        R("REL-110", "fragment:x:price:row2", "edition:x:price:2026"),
        R("REL-111", "fragment:x:price:row2", "artifact:x:price:2026"),
        E("PRV-006", "observation:x:price:2026", {"artifact_ref": "artifact:x:price:2026", "fragment_ref": "fragment:x:price:row2", "dataset_name": "tuition", "extraction_method": "parser", "observed_at": "2026-10-02T00:00:00+00:00", "raw_value": "01.03.02 | 699 000", "extraction_status": "ok", "recorded_at": "2026-10-02T00:00:05+00:00"}),
        R("REL-112", "observation:x:price:2026", "artifact:x:price:2026"),
        R("REL-113", "observation:x:price:2026", "fragment:x:price:row2"),
        E("PRV-007", "claim:x:price:699", {"subject_ref": "direction:x:01.03.02", "predicate": "tuition_amount", "value": "699000 RUB", "scope_refs": ["org:x"], "valid_period": {"start": "2026-09-01", "end": "2027-09-01"}, "observation_ref": "observation:x:price:2026", "claim_status": "candidate", "version": "1"}),
        R("REL-114", "claim:x:price:699", "observation:x:price:2026"),
        E("PRV-007", "claim:x:price:720", {"subject_ref": "direction:x:01.03.02", "predicate": "tuition_amount", "value": "720000 RUB", "scope_refs": ["org:x"], "valid_period": {"start": "2026-09-01", "end": "2027-09-01"}, "observation_ref": "observation:x:price:2026", "claim_status": "conflicted", "version": "2"}),
        R("REL-114", "claim:x:price:720", "observation:x:price:2026"),
        E("PRV-008", "evidence:x:price:699", {"claim_ref": "claim:x:price:699", "observation_ref": "observation:x:price:2026", "fragment_ref": "fragment:x:price:row2", "evidence_role": "supports", "strength": "primary", "quoted_text": "699 000", "availability_status": "available", "created_at": "2026-10-02T00:00:06+00:00"}),
        R("REL-115", "evidence:x:price:699", "claim:x:price:699"),
        R("REL-116", "evidence:x:price:699", "fragment:x:price:row2"),
        R("REL-117", "evidence:x:price:699", "observation:x:price:2026"),
        E("PRV-008", "evidence:x:price:720:missing", {"claim_ref": "claim:x:price:720", "evidence_role": "supports", "strength": "weak", "availability_status": "missing", "created_at": "2026-10-02T00:00:07+00:00"}),
        R("REL-115", "evidence:x:price:720:missing", "claim:x:price:720"),
        E("PRV-009", "contradiction:x:price", {"subject_ref": "direction:x:01.03.02", "predicate": "tuition_amount", "claim_refs": ["claim:x:price:699", "claim:x:price:720"], "scope_refs": ["org:x"], "status": "resolved", "detected_at": "2026-10-02T00:00:08+00:00", "resolution_note": "Официальный прайс-лист имеет приоритет; второе значение сохранено как конфликтующее."}),
        R("REL-118", "contradiction:x:price", "claim:x:price:699"),
        R("REL-118", "contradiction:x:price", "claim:x:price:720"),
        E("PRV-011", "policy:x:source-priority", {"policy_key": "official-primary-first", "scope": "tuition", "source_rank_rules": {"official_primary": 1, "official_secondary": 2, "aggregator": 3}, "version": "1", "status": "active", "tie_breaker": "editorial_decision"}),
        E("GOV-001", "actor:editor:1", {"actor_kind": "editor", "display_name": "редактор", "status": "active"}),
        E("GOV-007", "decision:x:price", {"decision_kind": "resolve", "target_refs": ["contradiction:x:price"], "actor_ref": "actor:editor:1", "decided_at": "2026-10-03T00:00:00+00:00", "rationale": "Приоритет официального прайс-листа", "evidence_refs": ["evidence:x:price:699"], "status": "effective"}, decided_at="2026-10-03T00:00:00+00:00"),
        R("REL-160", "decision:x:price", "actor:editor:1"),
        R("REL-119", "contradiction:x:price", "decision:x:price"),
        E("PRV-010", "fact:x:price:699", {"claim_refs": ["claim:x:price:699"], "subject_ref": "direction:x:01.03.02", "predicate": "tuition_amount", "accepted_value": "699000 RUB", "scope_refs": ["org:x"], "valid_period": {"start": "2026-09-01", "end": "2027-09-01"}, "decision_ref": "decision:x:price", "status": "accepted"}, valid_from="2026-09-01"),
        R("REL-120", "fact:x:price:699", "claim:x:price:699"),
        R("REL-121", "fact:x:price:699", "decision:x:price"),
    ]
    return {"fixture_id": "provenance-conflict", "synthetic": True, "note": "Synthetic instance built from the §12 two-official-sources scenario; base ontology/values are illustrative.", "context": {}, "entities": e, "relationships": []}


def career_fixture():
    e = [
        E("ORG-001", "org:x", {"official_name": "Тестовый университет", "organization_kind": "university", "status": "active"}),
        E("ORG-004", "unittype:department", {"code": "department", "name": "Кафедра", "definition": "Подразделение."}),
        E("ORG-003", "unit:x:1", {"name": "Кафедра 1", "unit_type_id": "unittype:department", "status": "active"}),
        R("REL-001", "org:x", "unit:x:1"),
        R("REL-002", "unit:x:1", "unittype:department"),
        E("PRG-001", "level:bachelor", {"code": "bachelor", "name": "Бакалавриат", "ordinal": 1, "definition": "Уровень."}),
        E("PRG-004", "direction:x:01.03.02", {"organization_ref": "org:x", "level_ref": "level:bachelor", "official_code": "01.03.02", "name": "Прикладная математика и информатика", "status": "active"}),
        R("REL-018", "direction:x:01.03.02", "org:x"),
        R("REL-020", "direction:x:01.03.02", "level:bachelor"),
        E("PRG-005", "program:x:1", {"owning_organizations": ["org:x"], "direction_ref": "direction:x:01.03.02", "name": "Программа X", "program_kind": "main", "status": "active"}),
        R("REL-021", "program:x:1", "direction:x:01.03.02"),
        R("REL-022", "program:x:1", "org:x"),
        E("PRG-007", "implementation:x:1:full", {"program_ref": "program:x:1", "study_form": "очная", "language": "ru", "status": "active"}),
        R("REL-024", "implementation:x:1:full", "program:x:1"),
        E("PUB-001", "release:x:2026", {"release_key": "x-2026:v1", "scope_org_ref": "org:x", "created_at": "2026-10-01T00:00:00+00:00", "activated_at": "2026-10-02T00:00:00+00:00", "manifest_digest": "e" * 64, "status": "active"}, valid_from="2026-10-02"),
        E("CAR-001", "test:interests", {"test_key": "interests", "name": "Тест интересов", "purpose": "Профориентация", "status": "active"}),
        E("CAR-002", "test:interests:v2", {"test_ref": "test:interests", "version_label": "v2", "question_count": 1, "scoring_model": {"scale": [0, 10]}, "status": "active"}),
        R("REL-136", "test:interests:v2", "test:interests"),
        E("CAR-003", "question:q1", {"test_version_ref": "test:interests:v2", "question_code": "q1", "text": "Что вам интересно?", "question_type": "single_choice", "dimension": "tech", "ordinal": 1}),
        R("REL-137", "question:q1", "test:interests:v2"),
        E("CAR-004", "option:q1:a", {"question_ref": "question:q1", "option_code": "a", "label": "Технологии", "weights": {"tech": 1}, "ordinal": 1}),
        R("REL-138", "option:q1:a", "question:q1"),
        E("CAR-005", "run:1", {"test_version_ref": "test:interests:v2", "started_at": "2026-10-05T00:00:00+00:00", "completed_at": "2026-10-05T00:05:00+00:00", "status": "completed"}),
        R("REL-139", "run:1", "test:interests:v2"),
        E("CAR-007", "algorithm:rec:v3", {"algorithm_key": "rec", "version_label": "v3", "description": "Сопоставление интересов", "parameters_digest": "f" * 64, "status": "active"}),
        E("CAR-006", "test-result:1", {"run_ref": "run:1", "interest_profile": {"tech": 8, "humanities": 3}, "algorithm_version_ref": "algorithm:rec:v3", "computed_at": "2026-10-05T00:06:00+00:00", "status": "ready"}),
        R("REL-140", "test-result:1", "run:1"),
        R("REL-141", "test-result:1", "algorithm:rec:v3"),
        E("CAR-008", "recommendation:1", {"test_result_ref": "test-result:1", "algorithm_version_ref": "algorithm:rec:v3", "academic_data_release_ref": "release:x:2026", "implementation_ref": "implementation:x:1:full", "relevance_score": 0.9, "rank": 1, "basis": "Профиль интересов совпал с содержанием программы", "promotion_ref": "promotion:1", "status": "active", "created_at": "2026-10-05T00:07:00+00:00"}),
        R("REL-142", "recommendation:1", "test-result:1"),
        R("REL-143", "recommendation:1", "algorithm:rec:v3"),
        R("REL-144", "recommendation:1", "release:x:2026"),
        R("REL-145", "recommendation:1", "implementation:x:1:full"),
        R("REL-146", "recommendation:1", "promotion:1"),
        E("GOV-010", "policy:saved-result", {"policy_key": "saved-result-1y", "data_category": "prof_test_saved_result", "retention_period": "1 year", "revocation_behavior": "token becomes unusable; payload hidden", "deletion_behavior": "payload deleted; audit retained", "version": "1", "status": "active"}),
        E("CAR-009", "saved:token1", {"token_hash": "1" * 64, "schema_version": "1", "release_ref": "release:x:2026", "algorithm_version_ref": "algorithm:rec:v3", "payload_digest": "2" * 64, "payload": {"profile": "tech"}, "created_at": "2026-10-05T00:08:00+00:00", "retention_policy_ref": "policy:saved-result", "status": "active"}),
        R("REL-147", "saved:token1", "release:x:2026"),
        R("REL-148", "saved:token1", "algorithm:rec:v3"),
        R("REL-149", "saved:token1", "policy:saved-result"),
        E("CAR-010", "promotion:1", {"promoted_ref": "program:x:1", "sponsor_ref": "org:x", "period": {"start": "2026-10-01", "end": "2026-12-31"}, "channel": "recommendations", "status": "active"}),
        E("CAR-011", "promotion-rule:1", {"promotion_ref": "promotion:1", "rule_kind": "ranking_boost", "ranking_effect": {"boost": 1}, "disclosure_text": "Продвигаемая программа", "version": "1", "status": "active"}),
        R("REL-153", "promotion-rule:1", "promotion:1"),
    ]
    return {"fixture_id": "career-recommendation", "synthetic": True, "note": "Synthetic; mimics the existing client/server boundary without claiming accounts or product recommendations.", "context": {}, "entities": e, "relationships": []}


def extensibility_fixture():
    e = [
        E("ORG-001", "org:x", {"official_name": "Тестовый университет", "organization_kind": "university", "status": "active"}),
        E("EXT-001", "vocab:unit-types", {"vocabulary_key": "unit-types", "name": "Типы подразделений", "scope": "global", "version": "1", "status": "active", "description": "Глобальный контролируемый справочник."}),
        E("EXT-002", "value:mega_faculty", {"vocabulary_ref": "vocab:unit-types", "code": "mega_faculty", "label": "Мегафакультет", "status": "active"}),
        R("REL-170", "value:mega_faculty", "vocab:unit-types"),
        E("EXT-003", "extension:mega_faculty", {"extension_key": "unit-type:mega_faculty", "extension_kind": "reference_value", "definition": "Новый тип подразделения, входящий в справочник и используемый через ORG-004.", "conceptual_type": "reference", "applies_to": "ORG-003/ORG-004", "version": "1", "status": "approved", "approved_by_decision_ref": "decision:ext", "valid_period": {"start": "2026-01-01", "end": None}}),
        E("GOV-001", "actor:editor:1", {"actor_kind": "editor", "display_name": "редактор", "status": "active"}),
        E("GOV-007", "decision:ext", {"decision_kind": "accept", "target_refs": ["extension:mega_faculty"], "actor_ref": "actor:editor:1", "decided_at": "2026-10-01T00:00:00+00:00", "rationale": "Тип подтверждён официальной структурой ИТМО", "status": "effective"}, decided_at="2026-10-01T00:00:00+00:00"),
        R("REL-160", "decision:ext", "actor:editor:1"),
        E("ORG-004", "unittype:mega_faculty", {"code": "mega_faculty", "name": "Мегафакультет", "definition": "Крупное объединение факультетов/институтов.", "allowed_parent_types": []}),
        E("ORG-003", "unit:x:mega", {"name": "Мегафакультет X", "unit_type_id": "unittype:mega_faculty", "status": "active"}),
        R("REL-001", "org:x", "unit:x:mega"),
        R("REL-002", "unit:x:mega", "unittype:mega_faculty"),
    ]
    return {"fixture_id": "extensibility-new-unit-type", "synthetic": True, "note": "Synthetic extension example grounded in ITMO mega-faculty evidence (EV-010).", "context": {}, "entities": e, "relationships": []}


def governance_fixture():
    e = [
        E("ORG-001", "org:x", {"official_name": "Тестовый университет", "organization_kind": "university", "status": "active"}),
        E("GOV-001", "actor:editor:1", {"actor_kind": "editor", "display_name": "редактор", "status": "active"}),
        E("GOV-001", "actor:reviewer:1", {"actor_kind": "editor", "display_name": "проверяющий", "status": "active"}),
        E("GOV-004", "proposal:1", {"proposal_type": "update", "target_ref": "org:x", "author_ref": "actor:editor:1", "status": "review", "created_at": "2026-10-01T00:00:00+00:00"}),
        R("REL-156", "proposal:1", "actor:editor:1"),
        E("GOV-005", "proposal:1:rev1", {"proposal_ref": "proposal:1", "revision_number": 1, "diff_payload": {"field": "official_name", "before": "X", "after": "X (new)"}, "author_ref": "actor:editor:1", "status": "review"}),
        R("REL-157", "proposal:1:rev1", "proposal:1"),
        E("GOV-006", "review:1", {"proposal_ref": "proposal:1", "reviewer_ref": "actor:reviewer:1", "review_kind": "factual", "verdict": "approve", "comment": "Сверено с документом", "reviewed_at": "2026-10-02T00:00:00+00:00"}),
        R("REL-158", "review:1", "proposal:1"),
        R("REL-159", "review:1", "actor:reviewer:1"),
        E("GOV-007", "decision:1", {"decision_kind": "accept", "target_refs": ["proposal:1"], "actor_ref": "actor:editor:1", "decided_at": "2026-10-03T00:00:00+00:00", "rationale": "Проверено и принято", "status": "effective"}, decided_at="2026-10-03T00:00:00+00:00"),
        R("REL-160", "decision:1", "actor:editor:1"),
        R("REL-161", "decision:1", "proposal:1"),
        E("PUB-001", "release:x:2026", {"release_key": "x-2026:v1", "scope_org_ref": "org:x", "created_at": "2026-10-04T00:00:00+00:00", "manifest_digest": "a" * 64, "status": "validated"}),
        E("PUB-002", "activation:x:2026", {"release_ref": "release:x:2026", "activated_at": "2026-10-05T00:00:00+00:00", "status": "active"}, published_at="2026-10-05T00:00:00+00:00"),
        R("REL-166", "activation:x:2026", "release:x:2026"),
        E("PUB-003", "publication:x:2026", {"target_ref": "release:x:2026", "release_ref": "release:x:2026", "channel": "site", "published_at": "2026-10-05T00:00:00+00:00", "published_by_ref": "actor:editor:1", "decision_ref": "decision:1", "status": "published"}, published_at="2026-10-05T00:00:00+00:00"),
        R("REL-167", "publication:x:2026", "release:x:2026"),
        R("REL-169", "publication:x:2026", "decision:1"),
    ]
    return {"fixture_id": "governance-publication", "synthetic": True, "note": "Synthetic workflow with no real personal data.", "context": {}, "entities": e, "relationships": []}


def temporal_fixture():
    return {
        "fixture_id": "temporal-cases",
        "synthetic": True,
        "assertions": [
            {"id": "TA-1", "value": 50000, "valid_from": "2026-01-01", "valid_to": "2026-09-01", "status": "accepted", "recorded_at": "2025-12-01T00:00:00+00:00", "published_at": "2025-12-02T00:00:00+00:00"},
            {"id": "TA-2", "value": 70000, "valid_from": "2026-09-01", "valid_to": "2027-09-01", "status": "accepted", "recorded_at": "2026-02-01T00:00:00+00:00", "published_at": "2026-02-02T00:00:00+00:00"},
            {"id": "TA-3", "value": 50000, "valid_from": "2026-01-01", "valid_to": "2026-09-01", "status": "superseded", "recorded_at": "2025-12-01T00:00:00+00:00", "published_at": "2025-12-02T00:00:00+00:00"},
        ],
        "correction": {"id": "TA-4", "value": 52000, "valid_from": "2026-01-01", "valid_to": "2026-09-01", "status": "accepted", "recorded_at": "2026-06-01T00:00:00+00:00", "published_at": "2026-06-02T00:00:00+00:00"},
        "questions": [
            {"id": "TQ-1", "kind": "in_force", "as_of": "2026-05-01", "expected": 50000},
            {"id": "TQ-2", "kind": "in_force", "as_of": "2026-10-01", "expected": 70000},
            {"id": "TQ-3", "kind": "known", "as_of": "2026-01-15", "expected_ids": ["TA-1", "TA-3"]},
            {"id": "TQ-4", "kind": "published", "as_of": "2026-01-15", "expected_ids": ["TA-1", "TA-3"]},
        ],
        "unknown_period": {"id": "TA-5", "value": 90000, "valid_from": None, "valid_to": None, "status": "accepted"},
    }


def negative_fixture():
    base = {
        "context": {},
        "entities": [
            E("ORG-001", "org:x", {"official_name": "X", "organization_kind": "university", "status": "active"}),
        ],
        "relationships": [],
    }
    def copy():
        return json.loads(json.dumps(base))
    cases = []
    x = copy(); x["entities"].append({"entity_id": "ORG-001", "instance_id": "org:x", "properties": {"official_name": "Y", "organization_kind": "university", "status": "active"}}); cases.append({"id": "NEG-01", "expected": "DUPLICATE_INSTANCE", "instance": x})
    x = copy(); x["entities"].append({"entity_id": "ORG-003", "instance_id": "unit:x", "properties": {"name": "U", "unit_type_id": "unittype:missing", "status": "active"}}); cases.append({"id": "NEG-02", "expected": "MISSING_REFERENCE", "instance": x})
    x = copy(); del x["entities"][0]["properties"]["official_name"]; cases.append({"id": "NEG-03", "expected": "MISSING_MANDATORY_PROPERTY", "instance": x})
    x = copy(); x["entities"][0]["properties"]["status"] = "on_fire"; cases.append({"id": "NEG-04", "expected": "INVALID_LIFECYCLE_STATE", "instance": x})
    x = copy(); x["entities"][0]["properties"]["unknown_field"] = 1; cases.append({"id": "NEG-05", "expected": "UNKNOWN_PROPERTY", "instance": x})
    x = copy(); x["entities"][0]["recorded_at"] = "2026-10-01T00:00:00+00:00"; x["entities"][0]["observed_at"] = "2026-10-02T00:00:00+00:00"; cases.append({"id": "NEG-06", "expected": "TEMPORAL_ORDER", "instance": x})
    x = copy(); x["entities"][0]["valid_from"] = "2026-02-01"; x["entities"][0]["valid_to"] = "2026-01-01"; cases.append({"id": "NEG-07", "expected": "INVALID_INTERVAL", "instance": x})
    x = copy(); x["entities"].append({"entity_id": "ORG-004", "instance_id": "ut", "properties": {"code": "x", "name": "X", "definition": "D"}}); cases.append({"id": "NEG-08", "expected": "UNKNOWN_ENTITY", "instance": {"context": {}, "entities": [{"entity_id": "ORG-999", "instance_id": "z", "properties": {}}], "relationships": []}})
    x = copy(); x["entities"].append({"entity_id": "ORG-003", "instance_id": "unit:x", "properties": {"name": "U", "unit_type_id": "unittype:missing", "status": "active"}}); x["relationships"] = [{"relationship_id": "REL-002", "source_id": "unit:x", "target_id": "unit:x"}]; cases.append({"id": "NEG-09", "expected": "RELATIONSHIP_TARGET_TYPE", "instance": x})
    x = copy(); x["context"] = {"release_id": "r1"}; x["entities"][0]["release_id"] = "r2"; cases.append({"id": "NEG-10", "expected": "RELEASE_MIXING", "instance": x})
    x = copy(); x["entities"][0]["properties"]["official_name"] = {"status": "banana"}; cases.append({"id": "NEG-11", "expected": "INVALID_EPISTEMIC_STATUS", "instance": x})
    x = copy(); x["entities"][0]["properties"]["official_name"] = {"status": "known"}; cases.append({"id": "NEG-12", "expected": "UNKNOWN_WITHOUT_VALUE", "instance": x})
    return {"fixture_id": "negative-instances", "note": "Each case must fail with the named code; the engine may report additional issues.", "cases": cases}


def dump(name, obj):
    if "entities" in obj:
        obj = dict(obj)
        obj["relationships"] = [x for x in obj["entities"] if "relationship_id" in x] + list(obj.get("relationships", []))
        obj["entities"] = [x for x in obj["entities"] if "entity_id" in x]
    with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def main():
    dump("real_bmstu_slice.json", bmstu_slice())
    dump("real_itmo_slice.json", itmo_slice())
    dump("real_urfu_slice.json", urfu_slice())
    # admission_places.json is built by build_places_fixture.py (Stage 02.1 semantics v2)
    dump("requirements.json", requirements_fixture())
    dump("provenance.json", provenance_fixture())
    dump("career.json", career_fixture())
    dump("extensibility.json", extensibility_fixture())
    dump("governance.json", governance_fixture())
    dump("temporal.json", temporal_fixture())
    dump("negative_instances.json", negative_fixture())
    print("fixtures written")


if __name__ == "__main__":
    main()
