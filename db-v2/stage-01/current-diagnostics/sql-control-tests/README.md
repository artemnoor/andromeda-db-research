# Контрольные SQL-тесты (известные наборы)

Запуск: отдельная одноразовая БД PostgreSQL 16 (`AUDIT_CONTROL_DB_DSN`), схема public пересоздаётся для каждого теста.
Точный SQL берётся из `current-diagnostics/queries.sql` по ID DQ.

| Тест | DQ | Сценарий | Статус | Ожидание / замечание |
| --- | --- | --- | --- | --- |
| CT01 | DQ02 | duplicate codes (single release) | **PASS** | [['A', 2, 2, 1, 'P1 | P2']] |
| CT02 | DQ02 | two releases: missing release_id filter | **FAIL_KNOWN** | Запрос группирует обе ревизии: rows=4, distinct_directions=2; для мультирелизной БД требуется фильтр active release. |
| CT03 | DQ11 | offering join counts | **PASS** | [['exact', 1, 1, 1, 1], ['unresolved', 2, 0, 2, 1]] |
| CT04 | DQ13 | two releases: coverage mixed across releases | **FAIL_KNOWN** | Запрос не фильтрует release: 4 rows_total и 3 with_evidence (смешение выпусков). |
| CT05 | DQ14 | resolved rows included despite 'open' title | **FAIL_KNOWN** | В запросе нет WHERE status='open'; resolved попадает в выдачу с заголовком «Открытые». |
| CT06 | DQ21 | study_plans aliases reuse curriculum column names | **FAIL_KNOWN** | Алиасы null_credits/null_semester/null_chair для study_plans на самом деле означают semester_count/education_year/profile_name_in_plan. |
| CT07 | DQ22 | NULL and zero are distinct | **PASS** | [['competition_pools', 1, 1, 3], ['tuition_assertions', 1, 1, 3], ['admission_statistics', 1, 1, 3], ['historical_admission_statistics', 1, 1, 3]] |
| CT08 | DQ32 | NULL and inverted periods | **PASS** | ['tuition_assertions', 1, 1, 2, 1, 1] |
| CT09 | DQ50 | naive join intentionally multiplies places | **PASS** | sum_over_links=200 — намеренно наивный JOIN, не фактическая сумма мест; 1 пул с >1 связью (у пула 2 places NULL, но связь одна). |
| CT10 | DQ51 | nullable subquery + NOT IN | **FAIL_KNOWN** | При NULL в подзапросе NOT IN возвращает пустой результат: offerings_without_pool=0. В текущей схеме offering_id NOT NULL, но запрос хрупкий; исправить на NOT EXISTS. |
| CT11 | DQ51 | normal non-null links | **PASS** | [[0, 2, 1, 1]] |
| CT12 | DQ61 | locator/quote/observed_at counts | **PASS** | [['source_backed', 3, 1, 2, 1, 1], ['manual_review', 1, 0, 0, 0, 1]] |
| CT13 | DQ62 | observations without artifact | **PASS** | [['ds1', 2, 1], ['ds2', 1, 1]] |
| CT14 | DQ70 | ON UPDATE omitted from grouping | **FAIL_KNOWN** | Добавить confupdtype в select/group by (или исправить заголовок). |
| CT15 | DQ72 | hardcoded table list excludes other release-scoped tables | **INFO_SCOPE_PARTIAL** | DQ72 — частичная проверка канонического списка; для P-01 использовать широкий запрос по release_id (57 из 67 без guard). |

Итог: PASS — корректные проверки; FAIL_KNOWN — выявленные дефекты/ограничения диагностического SQL (не продукта); INFO_SCOPE_PARTIAL — ограниченная область запроса.
