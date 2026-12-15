# Диагностика актуального импорта (PostgreSQL 16.12, release 296d966d…)

- Объект: чистая БД `academic_data_audit_dev` на PostgreSQL 16.12, миграции до `d1f4c7a92b60`, импорт checked-in bundle `bmstu-2026` (release_key `bmstu-2026:296d966d921e8640f149b21a317000997084e3858e1704c48bd21cfcd0404f2c:bmstu-2026-bundle-v5`, `reconciled=true`).
- Все 39 запросов выполнены в READ ONLY транзакции; production не опрашивался.
- **Отличия от historical v3 (`data-quality/`):** historical v3 — локальный снимок `de41afbb52c8` (311 admission_statistics, 783 historical, 13 886 evidence, 498 artifacts, 14 915 classification facts). Текущий импорт — 318, 889, 19 266 evidence, 551 artifacts (0 saved), classification не импортирована (0 строк DQ65/DQ66).
- **Важно:** см. `methodology-review.md` — выявлены ограничения/дефекты диагностического SQL (release filter, DQ14, DQ21, DQ51, DQ70, DQ72), проверенные контрольными наборами в `sql-control-tests/`. Исходные результаты ниже сохранены без изменений для сопоставимости.

## Результаты

### DQ01. Дубликаты кодов и названий направлений (`duplicates`)
Строк: 0 · Файл: `results/DQ01.csv`
_(пустой результат)_

### DQ02. Повторяющиеся коды образовательных программ (`duplicates`)
Строк: 3 · Файл: `results/DQ02.csv`

| code | rows | distinct_names | distinct_directions | names |
| --- | --- | --- | --- | --- |
| 12.03.04 | 11 | 11 | 1 | Биоинженерия живых систем / Биомедицинская инженерия в приборостроительной индустрии / Биомедицинска... |
| 15.05.01-04 | 2 | 2 | 1 | Инновационные технологии и оборудование аддитивных производств / Лазерные технологии и оборудование ... |
| 24.05.01(АК1) | 2 | 2 | 1 | Моделирование и информационные технологии проектирования ракетно-космических систем (отраслевая) / П... |

### DQ03. Дубликаты official_code и пустые атрибуты кафедр (`duplicates`)
Строк: 2 · Файл: `results/DQ03.csv`

| check_name | value | cnt |
| --- | --- | --- |
| null_official_code | <null> | 0 |
| null_faculty_name | <null> | 0 |

### DQ04. Программы без учебного плана и планы с несколькими версиями (`duplicates`)
Строк: 1 · Файл: `results/DQ04.csv`

| programs_without_plan | programs_with_multiple_plans | max_plans_per_program | parsed_plans | not_parsed_plans |
| --- | --- | --- | --- | --- |
| 0 | 0 | 1 | 127 | 25 |

### DQ05. Дубликаты строк учебного плана по названию и контексту (`duplicates`)
Строк: 1 · Файл: `results/DQ05.csv`

| duplicate_groups | extra_rows | max_rows_in_group |
| --- | --- | --- |
| 4 | 4 | 2 |

### DQ06. Дубли source_artifacts по sha256 и URL (`duplicates`)
Строк: 55 · Файл: `results/DQ06.csv`

| kind | value | cnt |
| --- | --- | --- |
| final_url | https://cloud-api.yandex.net/v1/disk/public/resources | 133 |
| final_url | https://api.www.bmstu.ru/majors/adernye-reaktory-i-materialy-140501 | 2 |
| final_url | https://api.www.bmstu.ru/majors/upravlenie-v-tehniceskih-sistemah-270304 | 2 |
| final_url | https://api.www.bmstu.ru/majors/informacionnye-sistemy-i-tehnologii-090302 | 2 |
| final_url | https://api.www.bmstu.ru/majors/sistemy-upravlenia-letatelnymi-apparatami-240506 | 2 |
| final_url | https://api.www.bmstu.ru/majors/dizajn-540301 | 2 |
| final_url | https://api.www.bmstu.ru/majors/proektirovanie-aviacionnyh-i-raketnyh-dvigatelej-240502 | 2 |
| final_url | https://api.www.bmstu.ru/majors/prikladnaa-matematika-i-informatika-010302 | 2 |
| final_url | https://api.www.bmstu.ru/majors/lingvistika-450302 | 2 |
| final_url | https://api.www.bmstu.ru/majors/ekonomika-380301 | 2 |
| ... ещё 45 строк в CSV |

### DQ07. Дубли source_relationships и source_evidence (`duplicates`)
Строк: 2 · Файл: `results/DQ07.csv`

| kind | duplicate_groups | extra_rows |
| --- | --- | --- |
| relationship_triple | 0 | 0 |
| evidence_artifact_field_locator | 0 | 0 |

### DQ10. Несвязанные ключи в source_relationships (по всем таблицам с external_key) (`links`)
Строк: 7 · Файл: `results/DQ10.csv`

| relation_type | total | unresolved_source | unresolved_target |
| --- | --- | --- | --- |
| offering_competes_in_pool | 2571 | 0 | 0 |
| offering_has_direction_exam_requirement | 206 | 0 | 0 |
| profile_has_profile_specific_curriculum | 152 | 0 | 0 |
| profile_is_issued_by_department | 152 | 0 | 0 |
| profile_belongs_to_direction | 152 | 0 | 0 |
| offering_involves_department_as_printed | 135 | 0 | 0 |
| direction_has_department | 110 | 0 | 0 |

### DQ11. Программы предложений без привязки к каталогу и кафедре (`links`)
Строк: 2 · Файл: `results/DQ11.csv`

| catalog_join_status | offerings | with_program | with_direction | with_department |
| --- | --- | --- | --- | --- |
| exact_official_codes_and_profile_name | 106 | 106 | 106 | 105 |
| unresolved | 21 | 0 | 21 | 18 |

### DQ12. Планы: статус привязки к профилю и расхождение кода (`links`)
Строк: 2 · Файл: `results/DQ12.csv`

| profile_link_status | status | plans | no_program | profile_code_mismatch | header_vs_profile_mismatch |
| --- | --- | --- | --- | --- | --- |
| verified | parsed | 127 | 0 | 0 | 48 |
| verified | unavailable | 25 | 0 | 0 | 0 |

### DQ13. Покрытие канонических строк evidence-связями (`links`)
Строк: 10 · Файл: `results/DQ13.csv`

| entity | rows_total | with_evidence |
| --- | --- | --- |
| competition_pools | 940 | 836 |
| admission_statistics | 318 | 318 |
| catalog_courses | 750 | 750 |
| curriculum_items | 14165 | 14165 |
| directions | 53 | 53 |
| educational_programs | 152 | 152 |
| historical_admission_statistics | 889 | 889 |
| program_offerings | 127 | 127 |
| study_plans | 152 | 152 |
| tuition_assertions | 340 | 340 |

### DQ14. Открытые ручные проверки по типам (`links`)
Строк: 25 · Файл: `results/DQ14.csv`

| status | issue_code | items | no_subject |
| --- | --- | --- | --- |
| open | record_reference_unresolved | 167 | 0 |
| open | tuition_direction_unresolved | 100 | 0 |
| open | authoritative_direction_quota_conflict | 80 | 0 |
| open | catalog_page_link_not_found_in_catalog_html | 53 | 0 |
| open | historical_statistic_direction_unresolved | 37 | 0 |
| open | historical_statistic_department_unresolved | 24 | 0 |
| open | profile_plan_has_no_downloadable_file | 22 | 0 |
| open | offering_to_catalog_profile_unresolved | 21 | 0 |
| open | official_source_fetch_failed | 18 | 0 |
| open | profile_campus_unverified | 9 | 0 |
| ... ещё 15 строк в CSV |

### DQ15. Деревья требований: сироты, пустые наборы, дубли (`links`)
Строк: 1 · Файл: `results/DQ15.csv`

| empty_sets | sets | roots | operator_without_op | exam_without_ref | exam_without_min_score |
| --- | --- | --- | --- | --- | --- |
| 0 | 81 | 81 | 0 | 0 | 0 |

### DQ20. Пустые значимые поля по ключевым таблицам (`empties`)
Строк: 5 · Файл: `results/DQ20.csv`

| entity | total | empty_code | empty_name | empty_description |
| --- | --- | --- | --- | --- |
| directions | 53 | 0 | 0 | 0 |
| educational_programs | 152 | 0 | 0 | 5 |
| departments | 77 | 0 | 0 | 0 |
| curriculum_items | 14165 | 0 | 599 | 289 |
| program_offerings | 127 | 21 | 0 | 74 |

### DQ21. Пустые значения в учебных строках и планах (`empties`)
Строк: 2 · Файл: `results/DQ21.csv`

| scope | null_hours | null_credits | null_semester | null_chair | zero_hours | zero_credits |
| --- | --- | --- | --- | --- | --- | --- |
| curriculum_items | 0 | 152 | 289 | 358 | 5 | 31 |
| study_plans | 25 | 25 | 25 | 48 | 0 | 0 |

### DQ22. Неопределённые места, стоимость и баллы (`empties`)
Строк: 4 · Файл: `results/DQ22.csv`

| entity | null_values | zero_values | total |
| --- | --- | --- | --- |
| competition_pools | 50 | 32 | 940 |
| tuition_assertions | 0 | 0 | 340 |
| admission_statistics | 93 | 0 | 318 |
| historical_admission_statistics | 136 | 0 | 889 |

### DQ30. Диапазоны часов, семестров, кредитов (`ranges`)
Строк: 1 · Файл: `results/DQ30.csv`

| min_hours | max_hours | min_semester | max_semester | min_credits | max_credits | hours_gt_500 | credits_gt_60 | semester_gt_12 | out_of_range |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 828 | 1 | 12 | 0.00 | 57.00 | 112 | 0 | 0 | 0 |

### DQ31. Диапазоны и противоречия мест, стоимости, баллов (`ranges`)
Строк: 4 · Файл: `results/DQ31.csv`

| entity | min_value | max_value | negative |
| --- | --- | --- | --- |
| competition_pools | 0 | 173 | 0 |
| tuition_assertions | 323640.00 | 779000.00 | 0 |
| admission_statistics | 138.00 | 298.00 | 0 |
| historical_admission_statistics | 124.00 | 296.00 | 0 |

### DQ32. Периоды действия и временные метки (`ranges`)
Строк: 4 · Файл: `results/DQ32.csv`

| tbl | null_valid_from | null_valid_to | null_observed_at | inverted_period | distinct_ingested_at |
| --- | --- | --- | --- | --- | --- |
| tuition_assertions | 340 | 340 | 0 | 0 | 1 |
| competition_pools | 940 | 940 | 104 | 0 | 1 |
| admission_statistics | 318 | 318 | 0 | 0 | 1 |
| historical_admission_statistics | 889 | 889 | 0 | 0 | 1 |

### DQ33. Ядро каталога без темпоральных полей (`ranges`)
Строк: 12 · Файл: `results/DQ33.csv`

| table_name | has_valid_from | has_observed_at |
| --- | --- | --- |
| admission_documents | False | False |
| catalog_courses | False | False |
| competition_pool_offerings | False | False |
| curriculum_items | False | False |
| departments | False | False |
| direction_departments | False | False |
| directions | False | False |
| educational_program_departments | False | False |
| educational_programs | False | False |
| program_offerings | False | False |
| ... ещё 2 строк в CSV |

### DQ40. Конкурсные пулы по областям: полнота мест и дубли ключа направления (`contradictions`)
Строк: 3 · Файл: `results/DQ40.csv`

| scope_level | pools | with_places | null_places | zero_places | sum_places | min_places | max_places | duplicate_logical_groups |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| direction | 104 | 54 | 50 | 8 | 194 | 0 | 10 | 0 |
| direction_and_target_organization | 582 | 582 | 0 | 0 | 1141 | 1 | 30 | 43 |
| offering | 254 | 254 | 0 | 24 | 6021 | 0 | 173 | 56 |

### DQ41. Противоречия стоимости (один профиль/год/категория — разные суммы) (`contradictions`)
Строк: 0 · Файл: `results/DQ41.csv`
_(пустой результат)_

### DQ42. Противоречия статистики (с учётом кафедры) и расхождения направлений (`contradictions`)
Строк: 4 · Файл: `results/DQ42.csv`

| kind | cnt |
| --- | --- |
| hist_conflict_groups_by_department | 0 |
| offering_direction_mismatch | 0 |
| pool_direction_mismatch | 0 |
| pool_offering_direction_mismatch | 0 |

### DQ43. Расхождения кодов кафедр/направлений и привязок (`contradictions`)
Строк: 4 · Файл: `results/DQ43.csv`

| kind | cnt |
| --- | --- |
| offering_department_code_mismatch | 0 |
| pool_department_code_mismatch | 0 |
| plan_profile_code_mismatch | 0 |
| curriculum_item_chair_not_in_departments | 13 |

### DQ50. Потенциальное повторное суммирование мест через связи пул-предложение (`double_count`)
Строк: 1 · Файл: `results/DQ50.csv`

| sum_pool_places | sum_over_links | pools_with_multiple_offerings | max_offerings_per_pool | total_links | explicit_quota_rows |
| --- | --- | --- | --- | --- | --- |
| 7356 | 10758 | 450 | 10 | 2571 | 0 |

### DQ51. Покрытие предложений пулами и пулы без предложений (`double_count`)
Строк: 1 · Файл: `results/DQ51.csv`

| offerings_without_pool | pools_without_offering | offering_scope_pools_unlinked | target_scope_pools_without_offering |
| --- | --- | --- | --- |
| 0 | 49 | 0 | 49 |

### DQ52. Неоднозначная принадлежность кафедрам (`double_count`)
Строк: 1 · Файл: `results/DQ52.csv`

| directions_with_multiple_departments | programs_with_multiple_departments | program_dept_null_relation_type | direction_dept_null_source_relation |
| --- | --- | --- | --- |
| 27 | 0 | 152 | 0 |

### DQ60. Артефакты источников: статусы хранения и полнота метаданных (`provenance`)
Строк: 3 · Файл: `results/DQ60.csv`

| storage_status | artifacts | no_sha | no_fetched_at | no_status_code |
| --- | --- | --- | --- | --- |
| omitted_by_user_request | 523 | 0 | 0 | 0 |
| omitted_privacy_sensitive_applicant_records | 24 | 0 | 0 | 0 |
| not_captured | 4 | 0 | 0 | 0 |

### DQ61. Свидетельства: статус проверки, локаторы и цитаты (`provenance`)
Строк: 2 · Файл: `results/DQ61.csv`

| verification_status | evidence | no_locator | no_quote | no_claim | no_observed_at |
| --- | --- | --- | --- | --- | --- |
| source_backed | 19262 | 0 | 19262 | 0 | 150 |
| manual_review | 4 | 0 | 4 | 0 | 4 |

### DQ62. Наблюдения источников по наборам данных (`provenance`)
Строк: 32 · Файл: `results/DQ62.csv`

| dataset_name | observations | without_artifact |
| --- | --- | --- |
| curriculum_items | 14165 | 5267 |
| relationships | 3478 | 2912 |
| competition_pools | 940 | 104 |
| historical_admission_statistics | 889 | 0 |
| courses | 750 | 0 |
| manual_review.csv | 560 | 556 |
| source_artifacts | 551 | 551 |
| tuition | 340 | 0 |
| admission_statistics | 318 | 0 |
| admission_plan_source_rows | 165 | 0 |
| ... ещё 22 строк в CSV |

### DQ63. Сведения о выпуске и импорте (`provenance`)
Строк: 1 · Файл: `results/DQ63.csv`

| release_key | source_bundle_sha256 | mapper_version | committed_at | status | reconciliation_status | schema_revision |
| --- | --- | --- | --- | --- | --- | --- |
| bmstu-2026:296d966d921e8640f149b21a317000997084e3858e1704c48bd21cfcd0404f2c:bmstu-2026-bundle-v5 | 296d966d921e8640f149b21a317000997084e3858e1704c48bd21cfcd0404f2c | bmstu-2026-bundle-v5 | 2026-12-15 02:45:56.471415+03:00 | committed | passed_with_gaps | d1f4c7a92b60 |

### DQ64. Сверка ссылок: наблюдения и связи против ручных проверок (`provenance`)
Строк: 1 · Файл: `results/DQ64.csv`

| manual_ref_unresolved | relationship_target_unresolved_known_tables |
| --- | --- |
| 167 | 0 |

### DQ65. Классификация предметов: статусы и расхождения по одноимённым дисциплинам (`provenance`)
Строк: 0 · Файл: `results/DQ65.csv`
Примечание: 0 строк: classification отсутствует в checked-in bundle; не свидетельствует об отсутствии проблем (см. historical DQ65).
_(пустой результат)_

### DQ66. Одинаковые названия дисциплин с разными категориями (`provenance`)
Строк: 1 · Файл: `results/DQ66.csv`
Примечание: 0 названий/0 категорий: classification не импортирована в текущую БД.

| titles_with_multiple_categories | titles_total | max_categories_per_title |
| --- | --- | --- |
| 0 | 0 |  |

### DQ70. Правила ON DELETE / ON UPDATE внешних ключей (`lifecycle`)
Строк: 3 · Файл: `results/DQ70.csv`

| on_delete | fk_count |
| --- | --- |
| CASCADE | 141 |
| RESTRICT | 44 |
| NO ACTION | 7 |

### DQ71. Триггеры неизменяемости и покрытие таблиц (`lifecycle`)
Строк: 19 · Файл: `results/DQ71.csv`

| table_name | tgname | function_name |
| --- | --- | --- |
| active_data_release | refresh_directus_read_model_after_active_release_change | refresh_directus_read_model |
| active_data_release | trg_active_release_must_be_reconciled | academic_data_guard_active_release_state |
| admission_requirement_sets | trg_admission_requirement_sets_committed_immutable | academic_data_guard_committed_fact |
| admission_statistics | trg_admission_statistics_committed_immutable | academic_data_guard_committed_fact |
| competition_pools | trg_competition_pools_committed_immutable | academic_data_guard_committed_fact |
| data_release_bundle_artifacts | trg_data_release_bundle_artifacts_append_only | academic_data_reject_release_bundle_mutation |
| data_releases | trg_active_release_cannot_be_invalidated | academic_data_guard_active_release_state |
| historical_admission_statistics | trg_historical_admission_statistics_committed_immutable | academic_data_guard_committed_fact |
| individual_achievement_policies | trg_individual_achievement_policies_committed_immutable | academic_data_guard_committed_fact |
| place_quota_assertions | trg_place_quota_assertions_committed_immutable | academic_data_guard_committed_fact |
| ... ещё 9 строк в CSV |

### DQ72. Таблицы канонического каталога без триггера неизменяемости (`lifecycle`)
Строк: 22 · Файл: `results/DQ72.csv`

| table_name |
| --- |
| admission_campaigns |
| admission_document_pages |
| admission_documents |
| admission_exams |
| admission_requirement_nodes |
| admission_result_sources |
| campaign_calendar_events |
| catalog_courses |
| competition_pool_offerings |
| curriculum_items |
| ... ещё 12 строк в CSV |

### DQ73. Расхождения release_id между связанными строками (выборочно) (`lifecycle`)
Строк: 6 · Файл: `results/DQ73.csv`

| kind | mismatches |
| --- | --- |
| offering_campaign_release | 0 |
| req_node_set_release | 0 |
| pool_offering_offering_release | 0 |
| pool_offering_release | 0 |
| bridge_evidence_release | 0 |
| curriculum_plan_release | 0 |

### DQ74. Сводка по сущностям (количества) (`lifecycle`)
Строк: 31 · Файл: `results/DQ74.csv`

| entity | rows |
| --- | --- |
| admission_campaigns | 1 |
| admission_document_pages | 74 |
| admission_documents | 17 |
| admission_exams | 11 |
| admission_requirement_nodes | 405 |
| admission_requirement_sets | 81 |
| admission_result_sources | 24 |
| admission_statistics | 318 |
| catalog_courses | 750 |
| competition_pool_offerings | 2571 |
| ... ещё 21 строк в CSV |
