"""Read-only data-quality diagnostics for the safe local copy of academic_data_2026.

Target: local read-only PostgreSQL copy of academic_data_2026_dev (snapshot revision de41afbb52c8, bundle v3, 2026-10-05/06).
Set AUDIT_LOCAL_DB_DSN to a SELECT-only loopback DSN.

The script never writes to the database. It writes reproducible SQL and CSV/MD results.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

import psycopg

import os
DSN = os.environ.get("AUDIT_LOCAL_DB_DSN", "postgresql://reader@127.0.0.1:55432/academic_data_2026_dev")
OUT = Path(__file__).resolve().parent
RESULTS = OUT / "results"

QUERIES: list[tuple[str, str, str, str]] = []


def q(qid: str, title: str, section: str, sql: str) -> None:
    QUERIES.append((qid, title, section, sql.strip()))


# --- 1. Duplicates -----------------------------------------------------------
q("DQ01", "Дубликаты кодов и названий направлений", "duplicates", """
select 'direction_code' as kind, code as value, count(*) as cnt
from directions group by code having count(*) > 1
union all
select 'direction_name', name, count(*)
from directions group by name having count(*) > 1
order by 1, 3 desc
""")

q("DQ02", "Повторяющиеся коды образовательных программ", "duplicates", """
select code, count(*) as rows, count(distinct name) as distinct_names,
       count(distinct direction_id) as distinct_directions,
       string_agg(distinct name, ' | ' order by name) as names
from educational_programs
group by code
having count(*) > 1
order by rows desc, code
""")

q("DQ03", "Дубликаты official_code и пустые атрибуты кафедр", "duplicates", """
select 'duplicate_official_code' as check_name, official_code as value, count(*) as cnt
from departments where official_code is not null
group by official_code having count(*) > 1
union all
select 'null_official_code', '<null>', count(*) from departments where official_code is null
union all
select 'null_faculty_name', '<null>', count(*) from departments where faculty_name is null or trim(faculty_name) = ''
""")

q("DQ04", "Программы без учебного плана и планы с несколькими версиями", "duplicates", """
select
  (select count(*) from educational_programs p
    where not exists (select 1 from study_plans sp where sp.program_id = p.id)) as programs_without_plan,
  (select count(*) from (select program_id from study_plans group by program_id having count(*) > 1) x) as programs_with_multiple_plans,
  (select max(c) from (select count(*) c from study_plans group by program_id) x) as max_plans_per_program,
  (select count(*) from study_plans where status = 'parsed') as parsed_plans,
  (select count(*) from study_plans where status <> 'parsed') as not_parsed_plans
""")

q("DQ05", "Дубликаты строк учебного плана по названию и контексту", "duplicates", """
with norm as (
  select study_plan_id, lower(regexp_replace(discipline_name, '\\s+', ' ', 'g')) as title,
         coalesce(semester, -1) as sem,
         coalesce(chair_name, '') as chair,
         count(*) as cnt
  from curriculum_items
  group by 1,2,3,4
)
select count(*) as duplicate_groups, coalesce(sum(cnt - 1), 0) as extra_rows,
       max(cnt) as max_rows_in_group
from norm where cnt > 1
""")

q("DQ06", "Дубли source_artifacts по sha256 и URL", "duplicates", """
select 'sha256' as kind, sha256 as value, count(*) as cnt
from source_artifacts where sha256 is not null group by sha256 having count(*) > 1
union all
select 'final_url', coalesce(final_url, requested_url), count(*)
from source_artifacts
where coalesce(final_url, requested_url) is not null
group by coalesce(final_url, requested_url) having count(*) > 1
order by 1, 3 desc
""")

q("DQ07", "Дубли source_relationships и source_evidence", "duplicates", """
select 'relationship_triple' as kind, count(*) as duplicate_groups, coalesce(sum(cnt - 1), 0) as extra_rows
from (select relation_type, source_key, target_key, count(*) cnt
      from source_relationships group by 1,2,3 having count(*) > 1) x
union all
select 'evidence_artifact_field_locator',
       count(*), coalesce(sum(cnt - 1), 0)
from (select source_artifact_id, field_path, coalesce(locator::text, '') as loc, count(*) cnt
      from source_evidence group by 1,2,3 having count(*) > 1) y
""")

# --- 2. Lost links / orphans -------------------------------------------------
q("DQ10", "Несвязанные ключи в source_relationships (по всем таблицам с external_key)", "links", """
with all_keys as (
  select 'universities' t, external_key k from universities union all
  select 'directions', external_key from directions union all
  select 'departments', external_key from departments union all
  select 'direction_departments', external_key from direction_departments union all
  select 'educational_programs', external_key from educational_programs union all
  select 'educational_program_departments', external_key from educational_program_departments union all
  select 'catalog_courses', external_key from catalog_courses union all
  select 'study_plans', external_key from study_plans union all
  select 'curriculum_items', external_key from curriculum_items union all
  select 'admission_campaigns', external_key from admission_campaigns union all
  select 'campaign_calendar_events', external_key from campaign_calendar_events union all
  select 'program_offerings', external_key from program_offerings union all
  select 'competition_pools', external_key from competition_pools union all
  select 'competition_pool_offerings', external_key from competition_pool_offerings union all
  select 'place_quota_assertions', external_key from place_quota_assertions union all
  select 'admission_exams', external_key from admission_exams union all
  select 'admission_requirement_sets', external_key from admission_requirement_sets union all
  select 'admission_requirement_nodes', external_key from admission_requirement_nodes union all
  select 'offering_requirement_links', external_key from offering_requirement_links union all
  select 'tuition_assertions', external_key from tuition_assertions union all
  select 'historical_admission_statistics', external_key from historical_admission_statistics union all
  select 'admission_statistics', external_key from admission_statistics union all
  select 'individual_achievement_policies', external_key from individual_achievement_policies union all
  select 'admission_documents', external_key from admission_documents union all
  select 'admission_document_pages', external_key from admission_document_pages union all
  select 'admission_result_sources', external_key from admission_result_sources union all
  select 'source_artifacts', external_key from source_artifacts union all
  select 'source_relationships', external_key from source_relationships union all
  select 'manual_review_items', external_key from manual_review_items union all
  select 'academic_data_alembic_version', version_num from academic_data_alembic_version
)
select sr.relation_type,
       count(*) as total,
       count(*) filter (where not exists (select 1 from all_keys k where k.k = sr.source_key)) as unresolved_source,
       count(*) filter (where not exists (select 1 from all_keys k where k.k = sr.target_key)) as unresolved_target
from source_relationships sr
group by 1
order by total desc
""")

q("DQ11", "Программы предложений без привязки к каталогу и кафедре", "links", """
select catalog_join_status,
       count(*) as offerings,
       count(program_id) as with_program,
       count(direction_id) as with_direction,
       count(department_id) as with_department
from program_offerings
group by 1 order by 2 desc
""")

q("DQ12", "Планы: статус привязки к профилю и расхождение кода", "links", """
select sp.profile_link_status, sp.status,
       count(*) as plans,
       count(*) filter (where sp.program_id is null) as no_program,
       count(*) filter (where sp.profile_code is not null and p.code is not null and sp.profile_code <> p.code) as profile_code_mismatch,
       count(*) filter (where sp.header_profile_code is not null and sp.profile_code is not null and sp.header_profile_code <> sp.profile_code) as header_vs_profile_mismatch
from study_plans sp
left join educational_programs p on p.id = sp.program_id
group by 1,2 order by 3 desc
""")

q("DQ13", "Покрытие канонических строк evidence-связями", "links", """
select * from (
  select 'directions' as entity, (select count(*) from directions) as rows_total,
         (select count(distinct direction_id) from direction_evidence) as with_evidence
  union all select 'educational_programs', (select count(*) from educational_programs), (select count(distinct program_id) from program_evidence)
  union all select 'study_plans', (select count(*) from study_plans), (select count(distinct study_plan_id) from study_plan_evidence)
  union all select 'curriculum_items', (select count(*) from curriculum_items), (select count(distinct curriculum_item_id) from curriculum_evidence)
  union all select 'catalog_courses', (select count(*) from catalog_courses), (select count(distinct course_id) from catalog_course_evidence)
  union all select 'program_offerings', (select count(*) from program_offerings), (select count(distinct offering_id) from offering_evidence)
  union all select 'competition_pools', (select count(*) from competition_pools), (select count(distinct pool_id) from competition_pool_evidence)
  union all select 'tuition_assertions', (select count(*) from tuition_assertions), (select count(distinct tuition_assertion_id) from tuition_evidence)
  union all select 'admission_statistics', (select count(*) from admission_statistics), (select count(distinct statistic_id) from admission_statistic_evidence)
  union all select 'historical_admission_statistics', (select count(*) from historical_admission_statistics), (select count(distinct statistic_id) from historical_statistic_evidence)
) z
order by rows_total - with_evidence desc, entity
""")

q("DQ14", "Открытые ручные проверки по типам", "links", """
select status, issue_code, count(*) as items,
       count(*) filter (where subject_type is null) as no_subject
from manual_review_items
group by 1,2
order by items desc
""")

q("DQ15", "Деревья требований: сироты, пустые наборы, дубли", "links", """
with node_issues as (
  select count(*) filter (where parent_id is null) as roots,
         count(*) filter (where node_kind = 'operator' and operator is null) as operator_without_op,
         count(*) filter (where node_kind = 'exam' and exam_id is null) as exam_without_ref,
         count(*) filter (where node_kind = 'exam' and minimum_score is null) as exam_without_min_score
  from admission_requirement_nodes
)
select (select count(*) from admission_requirement_sets where id not in (select requirement_set_id from admission_requirement_nodes)) as empty_sets,
       (select count(*) from admission_requirement_sets) as sets,
       n.*
from node_issues n
""")

# --- 3. Empty / semantic mandatory values ------------------------------------
q("DQ20", "Пустые значимые поля по ключевым таблицам", "empties", """
select 'directions' as entity, count(*) as total,
       count(*) filter (where code is null or trim(code)='') as empty_code,
       count(*) filter (where name is null or trim(name)='') as empty_name,
       count(*) filter (where description is null or trim(description)='') as empty_description
from directions
union all
select 'educational_programs', count(*),
       count(*) filter (where code is null or trim(code)=''),
       count(*) filter (where name is null or trim(name)=''),
       count(*) filter (where description is null or trim(description)='')
from educational_programs
union all
select 'departments', count(*),
       count(*) filter (where official_code is null or trim(official_code)=''),
       count(*) filter (where name is null or trim(name)=''),
       count(*) filter (where faculty_name is null or trim(faculty_name)='')
from departments
union all
select 'curriculum_items', count(*),
       count(*) filter (where discipline_name is null or trim(discipline_name)=''),
       count(*) filter (where assessment_type is null or trim(assessment_type)=''),
       count(*) filter (where semester is null)
from curriculum_items
union all
select 'program_offerings', count(*),
       count(*) filter (where program_id is null),
       count(*) filter (where program_name_in_document is null),
       count(*) filter (where study_form is null)
from program_offerings
""")

q("DQ21", "Пустые значения в учебных строках и планах", "empties", """
select 'curriculum_items' as scope,
       count(*) filter (where hours is null) as null_hours,
       count(*) filter (where credits is null) as null_credits,
       count(*) filter (where semester is null) as null_semester,
       count(*) filter (where chair_name is null or trim(chair_name)='') as null_chair,
       count(*) filter (where hours = 0) as zero_hours,
       count(*) filter (where credits = 0) as zero_credits
from curriculum_items
union all
select 'study_plans',
       count(*) filter (where total_academic_hours is null),
       count(*) filter (where semester_count is null),
       count(*) filter (where education_year is null),
       count(*) filter (where profile_name_in_plan is null),
       count(*) filter (where semester_count = 0),
       count(*) filter (where total_academic_hours = 0)
from study_plans
""")

q("DQ22", "Неопределённые места, стоимость и баллы", "empties", """
select 'competition_pools' as entity,
       count(*) filter (where places is null) as null_values,
       count(*) filter (where places = 0) as zero_values,
       count(*) as total
from competition_pools
union all
select 'tuition_assertions', count(*) filter (where amount is null), count(*) filter (where amount = 0), count(*) from tuition_assertions
union all
select 'admission_statistics', count(*) filter (where score is null), count(*) filter (where score = 0), count(*) from admission_statistics
union all
select 'historical_admission_statistics', count(*) filter (where minimum_score is null), count(*) filter (where minimum_score = 0), count(*) from historical_admission_statistics
""")

# --- 4. Ranges / types -------------------------------------------------------
q("DQ30", "Диапазоны часов, семестров, кредитов", "ranges", """
select min(hours) as min_hours, max(hours) as max_hours,
       min(semester) as min_semester, max(semester) as max_semester,
       min(credits) as min_credits, max(credits) as max_credits,
       count(*) filter (where hours > 500) as hours_gt_500,
       count(*) filter (where credits > 60) as credits_gt_60,
       count(*) filter (where semester > 12) as semester_gt_12,
       count(*) filter (where hours < 0 or credits < 0 or semester < 1) as out_of_range
from curriculum_items
""")

q("DQ31", "Диапазоны и противоречия мест, стоимости, баллов", "ranges", """
select 'competition_pools' as entity,
       min(places) as min_value, max(places) as max_value,
       count(*) filter (where places < 0) as negative
from competition_pools
union all
select 'tuition_assertions', min(amount), max(amount), count(*) filter (where amount < 0) from tuition_assertions
union all
select 'admission_statistics', min(score), max(score), count(*) filter (where score < 0 or score > 300) from admission_statistics
union all
select 'historical_admission_statistics', min(minimum_score), max(maximum_score),
       count(*) filter (where minimum_score > maximum_score or minimum_score < 0 or maximum_score > 300)
from historical_admission_statistics
""")

q("DQ32", "Периоды действия и временные метки", "ranges", """
select 'tuition_assertions' as tbl,
       count(*) filter (where valid_from is null) as null_valid_from,
       count(*) filter (where valid_to is null) as null_valid_to,
       count(*) filter (where observed_at is null) as null_observed_at,
       count(*) filter (where valid_from is not null and valid_to is not null and valid_from > valid_to) as inverted_period,
       count(distinct ingested_at) as distinct_ingested_at
from tuition_assertions
union all
select 'competition_pools',
       count(*) filter (where valid_from is null), count(*) filter (where valid_to is null),
       count(*) filter (where observed_at is null),
       count(*) filter (where valid_from is not null and valid_to is not null and valid_from > valid_to),
       count(distinct ingested_at)
from competition_pools
union all
select 'admission_statistics',
       count(*) filter (where valid_from is null), count(*) filter (where valid_to is null),
       count(*) filter (where observed_at is null),
       count(*) filter (where valid_from is not null and valid_to is not null and valid_from > valid_to),
       count(distinct ingested_at)
from admission_statistics
union all
select 'historical_admission_statistics',
       count(*) filter (where valid_from is null), count(*) filter (where valid_to is null),
       count(*) filter (where observed_at is null),
       count(*) filter (where valid_from is not null and valid_to is not null and valid_from > valid_to),
       count(distinct ingested_at)
from historical_admission_statistics
""")

q("DQ33", "Ядро каталога без темпоральных полей", "ranges", """
select t.table_name,
       bool_or(c.column_name = 'valid_from') as has_valid_from,
       bool_or(c.column_name = 'observed_at') as has_observed_at
from information_schema.tables t
join information_schema.columns c
  on c.table_schema = t.table_schema and c.table_name = t.table_name
where t.table_schema = 'public' and t.table_type = 'BASE TABLE'
  and t.table_name in ('universities','directions','departments','direction_departments',
                       'educational_programs','educational_program_departments',
                       'study_plans','curriculum_items','catalog_courses',
                       'program_offerings','competition_pool_offerings',
                       'individual_achievement_policies','admission_documents')
group by t.table_name
having not bool_or(c.column_name = 'valid_from')
order by 1
""")

# --- 5. Contradictions -------------------------------------------------------
q("DQ40", "Конкурсные пулы по областям: полнота мест и дубли ключа направления", "contradictions", """
select scope_level,
       count(*) as pools,
       count(places) as with_places,
       count(*) filter (where places is null) as null_places,
       count(*) filter (where places = 0) as zero_places,
       sum(places) as sum_places,
       min(places) as min_places,
       max(places) as max_places,
       (select count(*) from (
          select campaign_id, direction_id, coalesce(funding_type_code,''), coalesce(quota_type_code,'')
          from competition_pools cp2
          where cp2.scope_level = cp.scope_level
          group by 1,2,3,4
          having count(*) > 1
        ) d) as duplicate_logical_groups
from competition_pools cp
group by scope_level
order by scope_level
""")

q("DQ41", "Противоречия стоимости (один профиль/год/категория — разные суммы)", "contradictions", """
select direction_code, academic_year_label, table_category,
       count(*) as rows, count(distinct amount) as distinct_amounts,
       min(amount) as min_amount, max(amount) as max_amount
from tuition_assertions
group by 1,2,3
having count(distinct amount) > 1
order by distinct_amounts desc, rows desc
limit 30
""")

q("DQ42", "Противоречия статистики (с учётом кафедры) и расхождения направлений", "contradictions", """
with hist as (
  select direction_id, department_id, admission_year, outcome_type,
         coalesce(scope_type,'') as scope_type, coalesce(scope_label,'') as scope_label,
         coalesce(funding_type_code,'') as funding_type_code,
         coalesce(study_form,'') as study_form,
         count(distinct minimum_score) as dmin,
         count(distinct average_score) as davg, count(*) as cnt
  from historical_admission_statistics
  group by 1,2,3,4,5,6,7,8
)
select 'hist_conflict_groups_by_department' as kind, count(*) as cnt from hist where dmin > 1 or davg > 1
union all
select 'offering_direction_mismatch', count(*)
from program_offerings o join directions d on d.id = o.direction_id
where o.direction_code is not null and o.direction_code <> d.code
union all
select 'pool_direction_mismatch', count(*)
from competition_pools p join directions d on d.id = p.direction_id
where p.direction_code is not null and p.direction_code <> d.code
union all
select 'pool_offering_direction_mismatch', count(*)
from competition_pool_offerings po
join competition_pools p on p.id = po.pool_id
join program_offerings o on o.id = po.offering_id
where p.direction_id is not null and o.direction_id is not null and p.direction_id <> o.direction_id
""")

q("DQ43", "Расхождения кодов кафедр/направлений и привязок", "contradictions", """
select 'offering_department_code_mismatch' as kind, count(*) as cnt
from program_offerings o join departments d on d.id = o.department_id
where o.department_code is not null and d.official_code is not null and o.department_code <> d.official_code
union all
select 'pool_department_code_mismatch', count(*)
from competition_pools p join departments d on d.id = p.department_id
where p.department_code is not null and d.official_code is not null and p.department_code <> d.official_code
union all
select 'plan_profile_code_mismatch', count(*)
from study_plans sp join educational_programs ep on ep.id = sp.program_id
where sp.profile_code is not null and sp.profile_code <> ep.code
union all
select 'curriculum_item_chair_not_in_departments', count(distinct ci.chair_name)
from curriculum_items ci
where ci.chair_name is not null and ci.chair_name <> ''
  and not exists (select 1 from departments d where d.name ilike '%' || ci.chair_name || '%' or d.official_code = ci.chair_name)
""")

# --- 6. Double counting / ambiguity -----------------------------------------
q("DQ50", "Потенциальное повторное суммирование мест через связи пул-предложение", "double_count", """
with per_pool as (
  select p.id, p.places, count(po.offering_id) as linked_offerings
  from competition_pools p
  left join competition_pool_offerings po on po.pool_id = p.id
  group by p.id, p.places
)
select
  (select sum(places) from competition_pools) as sum_pool_places,
  (select sum(p.places) from competition_pool_offerings po join competition_pools p on p.id = po.pool_id) as sum_over_links,
  (select count(*) from per_pool where linked_offerings > 1) as pools_with_multiple_offerings,
  (select max(linked_offerings) from per_pool) as max_offerings_per_pool,
  (select count(*) from competition_pool_offerings) as total_links,
  (select count(*) from place_quota_assertions) as explicit_quota_rows
""")

q("DQ51", "Покрытие предложений пулами и пулы без предложений", "double_count", """
select
  (select count(*) from program_offerings where id not in (select offering_id from competition_pool_offerings)) as offerings_without_pool,
  (select count(*) from competition_pools where id not in (select pool_id from competition_pool_offerings)) as pools_without_offering,
  (select count(*) from competition_pools where scope_level = 'offering' and id not in
     (select pool_id from competition_pool_offerings where offering_id is not null)) as offering_scope_pools_unlinked,
  (select count(*) from competition_pools where scope_level = 'direction_and_target_organization' and id not in
     (select pool_id from competition_pool_offerings)) as target_scope_pools_without_offering
""")

q("DQ52", "Неоднозначная принадлежность кафедрам", "double_count", """
select
  (select count(*) from (select direction_id from direction_departments group by 1 having count(*) > 1) x) as directions_with_multiple_departments,
  (select count(*) from (select program_id from educational_program_departments group by 1 having count(*) > 1) x) as programs_with_multiple_departments,
  (select count(*) from educational_program_departments where relation_type is null or relation_type = '') as program_dept_null_relation_type,
  (select count(*) from direction_departments where source_relation_type is null) as direction_dept_null_source_relation
""")

# --- 7. Provenance / source vs stored fact -----------------------------------
q("DQ60", "Артефакты источников: статусы хранения и полнота метаданных", "provenance", """
select storage_status, count(*) as artifacts,
       count(*) filter (where sha256 is null) as no_sha,
       count(*) filter (where fetched_at is null) as no_fetched_at,
       count(*) filter (where status_code is null) as no_status_code
from source_artifacts group by 1 order by 2 desc
""")

q("DQ61", "Свидетельства: статус проверки, локаторы и цитаты", "provenance", """
select verification_status, count(*) as evidence,
       count(*) filter (where locator is null) as no_locator,
       count(*) filter (where quoted_fragment is null or quoted_fragment = '') as no_quote,
       count(*) filter (where claim is null or claim = '') as no_claim,
       count(*) filter (where observed_at is null) as no_observed_at
from source_evidence group by 1 order by 2 desc
""")

q("DQ62", "Наблюдения источников по наборам данных", "provenance", """
select dataset_name, count(*) as observations,
       count(*) filter (where source_artifact_id is null) as without_artifact
from source_observations
group by 1 order by observations desc
""")

q("DQ63", "Сведения о выпуске и импорте", "provenance", """
select release_key, source_bundle_sha256, mapper_version, committed_at, status,
       reconciliation_status, schema_revision
from data_releases
""")

q("DQ64", "Сверка ссылок: наблюдения и связи против ручных проверок", "provenance", """
select
  (select count(*) from manual_review_items where issue_code = 'record_reference_unresolved') as manual_ref_unresolved,
  (select count(*) from source_relationships sr
    where not exists (select 1 from educational_programs p where p.external_key = sr.target_key)
      and not exists (select 1 from directions d where d.external_key = sr.target_key)
      and not exists (select 1 from departments dep where dep.external_key = sr.target_key)
      and not exists (select 1 from program_offerings o where o.external_key = sr.target_key)
      and not exists (select 1 from competition_pools cp where cp.external_key = sr.target_key)
      and not exists (select 1 from study_plans sp where sp.external_key = sr.target_key)
      and not exists (select 1 from curriculum_items ci where ci.external_key = sr.target_key)
      and not exists (select 1 from admission_requirement_sets rs where rs.external_key = sr.target_key)
      and not exists (select 1 from admission_requirement_nodes rn where rn.external_key = sr.target_key)
      and not exists (select 1 from admission_exams e where e.external_key = sr.target_key)
      and not exists (select 1 from tuition_assertions t where t.external_key = sr.target_key)
      and not exists (select 1 from source_artifacts sa where sa.external_key = sr.target_key)
   ) as relationship_target_unresolved_known_tables
""")

q("DQ65", "Классификация предметов: статусы и расхождения по одноимённым дисциплинам", "provenance", """
select review_status, count(*) as facts,
       min(confidence) as min_confidence,
       round(avg(confidence), 4) as avg_confidence
from subject_classifications
group by 1
""")

q("DQ66", "Одинаковые названия дисциплин с разными категориями", "provenance", """
with titles as (
  select lower(regexp_replace(ci.discipline_name, '\\s+', ' ', 'g')) as title,
         count(distinct sc.category_code) as categories,
         count(distinct ci.id) as rows
  from subject_classifications sc
  join curriculum_items ci on ci.id = sc.curriculum_item_id
  where ci.discipline_name is not null
  group by 1
)
select count(*) filter (where categories > 1) as titles_with_multiple_categories,
       count(*) as titles_total,
       max(categories) as max_categories_per_title
from titles
""")

# --- 8. Constraints / lifecycle ----------------------------------------------
q("DQ70", "Правила ON DELETE / ON UPDATE внешних ключей", "lifecycle", """
select case confdeltype when 'a' then 'NO ACTION' when 'r' then 'RESTRICT'
       when 'c' then 'CASCADE' when 'n' then 'SET NULL' when 'd' then 'SET DEFAULT' end as on_delete,
       count(*) as fk_count
from pg_constraint
where contype = 'f'
  and connamespace = 'public'::regnamespace
group by 1 order by 2 desc
""")

q("DQ71", "Триггеры неизменяемости и покрытие таблиц", "lifecycle", """
select c.relname as table_name, t.tgname, p.proname as function_name
from pg_trigger t
join pg_class c on c.oid = t.tgrelid
join pg_namespace n on n.oid = c.relnamespace
join pg_proc p on p.oid = t.tgfoid
where not t.tgisinternal and n.nspname = 'public'
order by 1,2
""")

q("DQ72", "Таблицы канонического каталога без триггера неизменяемости", "lifecycle", """
select c.relname as table_name
from pg_class c join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relkind = 'r'
  and c.relname in ('universities','directions','departments','direction_departments',
                    'educational_programs','educational_program_departments','catalog_courses',
                    'study_plans','curriculum_items','program_offerings','competition_pool_offerings',
                    'admission_campaigns','campaign_calendar_events','admission_exams',
                    'admission_requirement_nodes','offering_requirement_links',
                    'individual_achievement_policies','admission_documents','admission_document_pages',
                    'admission_result_sources','source_artifacts','source_observations','source_evidence')
  and not exists (
    select 1 from pg_trigger t
    where t.tgrelid = c.oid and not t.tgisinternal
      and (t.tgname like '%immutable%' or t.tgname like '%append_only%')
  )
order by 1
""")

q("DQ73", "Расхождения release_id между связанными строками (выборочно)", "lifecycle", """
select 'pool_offering_release' as kind, count(*) as mismatches
from competition_pool_offerings po
join competition_pools p on p.id = po.pool_id
where po.release_id <> p.release_id
union all
select 'pool_offering_offering_release', count(*)
from competition_pool_offerings po join program_offerings o on o.id = po.offering_id
where po.release_id <> o.release_id
union all
select 'offering_campaign_release', count(*)
from program_offerings o join admission_campaigns c on c.id = o.campaign_id
where o.release_id <> c.release_id
union all
select 'curriculum_plan_release', count(*)
from curriculum_items ci join study_plans sp on sp.id = ci.study_plan_id
where ci.release_id <> sp.release_id
union all
select 'req_node_set_release', count(*)
from admission_requirement_nodes n join admission_requirement_sets s on s.id = n.requirement_set_id
where n.release_id <> s.release_id
union all
select 'bridge_evidence_release', count(*)
from direction_evidence b join source_evidence e on e.id = b.evidence_id
where b.release_id <> e.release_id
""")

q("DQ74", "Сводка по сущностям (количества)", "lifecycle", """
select 'universities' as entity, count(*) as rows from universities
union all select 'directions', count(*) from directions
union all select 'departments', count(*) from departments
union all select 'direction_departments', count(*) from direction_departments
union all select 'educational_programs', count(*) from educational_programs
union all select 'educational_program_departments', count(*) from educational_program_departments
union all select 'catalog_courses', count(*) from catalog_courses
union all select 'study_plans', count(*) from study_plans
union all select 'curriculum_items', count(*) from curriculum_items
union all select 'admission_campaigns', count(*) from admission_campaigns
union all select 'program_offerings', count(*) from program_offerings
union all select 'competition_pools', count(*) from competition_pools
union all select 'competition_pool_offerings', count(*) from competition_pool_offerings
union all select 'place_quota_assertions', count(*) from place_quota_assertions
union all select 'admission_exams', count(*) from admission_exams
union all select 'admission_requirement_sets', count(*) from admission_requirement_sets
union all select 'admission_requirement_nodes', count(*) from admission_requirement_nodes
union all select 'offering_requirement_links', count(*) from offering_requirement_links
union all select 'tuition_assertions', count(*) from tuition_assertions
union all select 'historical_admission_statistics', count(*) from historical_admission_statistics
union all select 'admission_statistics', count(*) from admission_statistics
union all select 'individual_achievement_policies', count(*) from individual_achievement_policies
union all select 'admission_documents', count(*) from admission_documents
union all select 'admission_document_pages', count(*) from admission_document_pages
union all select 'admission_result_sources', count(*) from admission_result_sources
union all select 'source_artifacts', count(*) from source_artifacts
union all select 'source_observations', count(*) from source_observations
union all select 'source_evidence', count(*) from source_evidence
union all select 'source_relationships', count(*) from source_relationships
union all select 'manual_review_items', count(*) from manual_review_items
union all select 'subject_classifications', count(*) from subject_classifications
order by 1
""")


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    sql_doc = [
        "-- Воспроизводимые диагностические запросы Stage 01.",
        "-- Цель: безопасная локальная копия academic_data_2026_dev (127.0.0.1:55432),",
        "-- роль academic_data_local_reader (только SELECT), ревизия de41afbb52c8,",
        "-- снимок bundle v3 от 2026-10-05. Не production.",
        "",
    ]
    summary = [
        "# Результаты диагностики локальной копии БД (реальные данные)",
        "",
        f"- Дата выполнения: {dt.datetime.now().isoformat(timespec='seconds')}",
        f"- DSN хоста/БД: `127.0.0.1:55432 / academic_data_2026_dev` (роль только чтения `academic_data_local_reader`)",
        "- Снимок: ревизия `de41afbb52c8`, bundle v3, дамп от 2026-10-05/06; **не production и не текущий head**.",
        "- Все запросы выполнялись в READ ONLY транзакции; см. `queries.sql`.",
        "",
    ]
    result_index = []
    with psycopg.connect(DSN) as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            for qid, title, section, sql in QUERIES:
                sql_doc.append(f"-- {qid} [{section}] {title}\n{sql};\n")
                summary.append(f"## {qid}. {title} (`{section}`)")
                summary.append("")
                try:
                    cur.execute(sql)
                    cols = [d.name for d in cur.description]
                    rows = cur.fetchall()
                except Exception as error:  # record and continue so all queries are validated
                    conn.rollback()
                    conn.read_only = True
                    result_index.append({"id": qid, "title": title, "section": section, "error": str(error), "file": None})
                    summary.append(f"**ОШИБКА ЗАПРОСА:** `{error}`")
                    summary.append("")
                    continue
                out_csv = RESULTS / f"{qid}.csv"
                with out_csv.open("w", encoding="utf-8-sig", newline="") as fh:
                    writer = csv.writer(fh)
                    writer.writerow(cols)
                    for row in rows:
                        writer.writerow(["" if v is None else v for v in row])
                result_index.append({"id": qid, "title": title, "section": section, "rows": len(rows), "columns": cols, "file": str(out_csv.name)})
                summary.append(f"Строк: {len(rows)} · Файл: `results/{out_csv.name}`")
                summary.append("")
                if rows:
                    shown = rows[:12]
                    summary.append("| " + " | ".join(cols) + " |")
                    summary.append("| " + " | ".join(["---"] * len(cols)) + " |")
                    for row in shown:
                        vals = []
                        for v in row:
                            text = "" if v is None else str(v).replace("\n", " ").replace("|", "/")
                            if len(text) > 120:
                                text = text[:117] + "..."
                            vals.append(text)
                        summary.append("| " + " | ".join(vals) + " |")
                    if len(rows) > len(shown):
                        summary.append(f"| ... ещё {len(rows) - len(shown)} строк в CSV |")
                    summary.append("")
                else:
                    summary.append("_(пустой результат)_")
                    summary.append("")
    (OUT / "queries.sql").write_text("\n".join(sql_doc), encoding="utf-8")
    (OUT / "diagnostics-summary.md").write_text("\n".join(summary), encoding="utf-8")
    (OUT / "results-index.json").write_text(json.dumps(result_index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"done: {len(QUERIES)} queries, results in {RESULTS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
