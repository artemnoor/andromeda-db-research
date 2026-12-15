# Stage 01 — Покрытие аудита (финальная редакция)

## 1. Источники, версии и глубина

| Источник | Ревизия/дата | Что исследовано | Глубина / ограничения |
| --- | --- | --- | --- |
| `artemnoor/andromeda` (публичный продукт) | `main` `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`, тег `v1.0.1`, 2026-12-12 | 17 миграций, 82 ORM-модели, API (29 путей), ingestion, frontend, site-editor, sqladmin, tests, docs, data/bmstu-2026, snapshot профтеста | Фактический PG16.12 прогон миграций/импорта/прав/39 SQL/тестов; production, Directus runtime, Playwright, live DAM/PDF не проверялись |
| Исторический снимок Stage 01 | commit `1183cfcdee9e6673824702daddf6d68b12d897a8`, 2026-10-27, head `a419d3e81b7c` | 16 миграций, 81 ORM, 82 таблицы; дельта-сравнение с `70d780f` | Файловое сравнение с учётом перемещений; 16/16 миграций идентичны; исторические артефакты в `historical/snapshot-1183cfc/` |
| Локальная безопасная копия v3 | `de41afbb52c8`, 2026-10-05 | 76 таблиц, 662 колонки; 39 SQL-диагностик; исторические DQ-результаты | Не production; historical v3: 311/783 статистик, 498 артефактов, 13 886 evidence, 14 915 classification; новые таблицы/колонки отсутствуют |
| Checked-in bundle `v1.0.1` | release `bmstu-2026:296d966d…:bmstu-2026-bundle-v5` | 28 JSONL + source_artifacts; validate/dry-run/import commit на PG16 | Данные идентичны снимку `1183cfc` после CRLF→LF; digest изменился; `validation_report.json` устарел (P-30) |
| Публичный snapshot профтеста | release_key `8431e244…`, 2026-11-29 | 152/130/22, 14 916 строк, 9 330/13 080/3 750 | Проверены заголовок/счётчики; массив profiles не копируется; mismatch с bundle (P-21) |
| Фундаментальное исследование 1–11 | `main` `7b8a6a3481c65674d7944c58c981c9bf53bad5ea` | 21 класс, 48 гипотез, 87 сценариев, checks7/current/retest/stage-10/11 | ID/статусы/критерии сверены; результаты этапов не изменялись |
| Смежные внутренние/legacy-системы | — | Исключены из публичного пакета | `EXCLUDED_MATERIALS.md`, EVC-040; локальная проверка была в исходном аудите |

## 2. Покрытие обязательных направлений

| Направление | Статус | Артефакты / объём | Ограничения |
| --- | --- | --- | --- |
| 1. Физическая БД (актуальная) | PASS | `schema-inventory.csv` (1905), `schema-columns.csv` (733), `schema-tables.csv` (197), `migrations.csv` (17), `schema-object-counts.json`, `schema-diff-head-vs-local.csv` (180) | PG16.12, head `d1f4c7a92b60`; сырые дампы/метаданные не публикуются; production не проверялся |
| 2. Предметные данные/сущности | PASS | `entities.csv` (35 сущностей, включая prof_test_saved_results, site_content_state, service admin) | Классификация текущего bundle не импортирована (0 строк); historical v3 — 14 915 |
| 3. Связи и семантика | PASS | `relationships.csv` (215: 192 FK + 23 implicit), `as-is-erd.mmd`, `implicit-relationships.mmd` | Строгий Mermaid-парсер в verifier; новые prof-test связи — логические, без FK |
| 4. Потоки данных, бизнес-правила, зависимости | PASS/PARTIAL | `data-flows.md` (13 потоков + prof-test flow), `business-rules.md`, `dependency-map.md` | Directus runtime/live-источники не проверялись; документация v1.0.1 местами устарела (P-29) |
| 5. Качество данных и методология SQL | PASS/PARTIAL | `current-diagnostics/` (39 SQL, summary, methodology-review, 15 control tests, reproductions), historical `data-quality/` | 6 FAIL_KNOWN method defects исправлены рекомендациями; multi-release фильтр отсутствует в исходных запросах; DQ65/DQ66 current пусты |
| 6. Проблемы и доказательства | PASS | `problem-register.csv` (29), `problem-status-delta.csv` (33), `evidence-coverage.csv` (40), `defects-and-fixes.csv` (18) | 4 внутренние проблемы исключены; production-неизвестность помечена AUDIT_LIMITATION |
| 7. Актуальность/дельта-аудит | PASS/PARTIAL | `current-version-delta.md`, `PROVENANCE.md`, `quantitative-claims.csv` (75) | Production/CI history/Playwright/admin runtime не проверялись |
| 8. Тестирование и воспроизводимость | PASS/PARTIAL | `current-test-results/` (README, pytest/frontend/bundle/snapshot/privileges/cluster logs), `verifier-negative-tests/`, `reproduce_cluster_check.ps1` | 289 passed, 1 дефект P-33, 9 skipped BLOCKED; 17/17 negative verifier tests; 12/12 cluster script scenarios |
| 9. Соответствие исследованию | PASS | `research-mapping.csv` (87), `hypotheses-mapping.csv` (48), `research-mapping-summary.json` | Финальные 25/13/10 и первые 19/7/22 разделены; сопоставление текущей системы аналитическое, не PASS испытания |
| 10. Независимое ревью/Quality Gate | PASS | `FINAL_REVIEW.md`, `GO-NO-GO.md` | CONDITIONAL GO; условия перечислены |

## 3. Фактические проверки

| Проверка | Результат | Где сохранено |
| --- | --- | --- |
| `academic-data db upgrade` (PG16.12) | head `d1f4c7a92b60`, EXIT=0 | `current-test-results/pg16-db-check.txt` |
| `bundle validate` | valid=true, 0 errors, 1 warning, 22 024 records, 551 artifacts, 560 manual_review; digest `296d966d…` | `current-test-results/bundle-validate-current.json`, `bundle-counts.json` |
| `bundle import --dry-run` | DB не открывается; release `…296d966d…` | `current-test-results/bundle-dryrun-current.json` |
| `bundle import --commit` | committed, reconciled=true, schema `d1f4c7a92b60` | `current-test-results/bundle-import-commit-report.json` |
| Права ролей | runtime SELECT 65; DML только 4 proposal; EXECUTE 2 функций; prof_test table недоступна; readonly EXECUTE=false | `current-test-results/pg16-privileges.json` |
| SQL-диагностика current | 39 запросов read-only; DQ22 93/318, historical 136/889; DQ50 7356/10758; DQ14 560; DQ13 14165/836; DQ61 19266 evidence | `current-diagnostics/` |
| SQL control tests | 15 сценариев: 8 PASS, 6 FAIL_KNOWN, 1 INFO_SCOPE_PARTIAL | `current-diagnostics/sql-control-tests/` |
| Prof-test reproductions | arbitrary releaseKey/programKey accepted; digest доверяется; 3 unique tokens -> 3 rows | `current-diagnostics/reproductions/` |
| Backend pytest PG16 | 299 collected; 279 passed/18 skipped/2 failed; повтор OSError PASS; 9 skipped отдельно PASS → 289 passed, 1 P-33, 9 BLOCKED | `current-test-results/README.md`, `pytest-*.log` |
| React Vitest / legacy | 199 passed/24 files; 23 passed | `current-test-results/vitest-current.log`, `legacy-test-current.log` |
| Верификатор/негативные тесты | baseline с source-root: 0 errors; 17/17 damage scenarios detected + positive control PASS | `evidence/verification-report.md`, `verifier-negative-tests/results.json` |
| Cluster script scenarios | 12/12 PASS: positive, no-config SKIP, bad-bin BLOCKED, wrong revision/tables/version/identity/database/object, already-running not owned (port 55433 остался готов), exception cleanup | `current-test-results/cluster-script-tests.md`, `cluster-script-test-results.json` |
| Historical baseline (1183cfc) | Python 181 passed/29 skipped/1 warning; React 180 (22 files); vanilla 23 | `evidence/*-baseline.log` |
| Research verify | `stage-07/code/verify_results.py` EXIT=0; final 25/13/10 vs first 19/7/22; scenarios 55/29/2/1 | `evidence/research-stage07-verify.log`, `evidence/research-mapping-summary.json` |

## 4. Непроверенное / BLOCKED

- Production-БД, production release key/digest, backup/restore, RPO/RTO (P-03).
- Directus runtime/HTTP smoke (1 skipped), live DAM и отсутствующие PDF-фикстуры (5+1 skipped), classification live snapshot (1 skipped), profile job (1 skipped).
- Playwright e2e, визуальная проверка, сборка frontend с живым API.
- Запуск `site-editor` и `sqladmin` (нет credentials/systemd/`defaults.json`); автоматических тестов для них в публичном repo нет.
- Классификация текущего bundle не импортирована (в bundle отсутствует).
- Исключённые материалы: внутренние/legacy-системы, сырые дампы/метаданные, локальные пути/инфраструктура (`EXCLUDED_MATERIALS.md`).
