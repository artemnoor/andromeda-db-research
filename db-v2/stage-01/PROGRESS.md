# Stage 01 — PROGRESS

Легенда: [x] выполнено, [~] в работе, [ ] ожидает. Stage 02 не начат.

## 0. Подготовка и исходная публикация
- [x] Изучены рабочее пространство, README, фундаментальное исследование 1–11.
- [x] Зафиксирован исторический снимок `1183cfcdee9e6673824702daddf6d68b12d897a8` (head `a419d3e81b7c`, 16 миграций).
- [x] Выполнена первичная публикация Stage 01 в ветку `db-v2/stage-01-audit` (коммит `0f92bf5`), `stage-01…stage-11` не изменялись.

## 1. Финальная доработка (refinement)
- [x] Зафиксирована актуальная публичная Андромеда `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, 17 миграций, head `d1f4c7a92b60`).
- [x] Проведён дельта-аудит `1183cfc`→`70d780f`: миграции 16/16 идентичны + `d1f4c7a92b60`; новая таблица/2 функции; POST prof-test API; site-editor/sqladmin; publication/classification/ingestion/frontend/docs; bundle/snapshot; `current-version-delta.md`.
- [x] Развёрнут локальный PostgreSQL 16.12; выполнены миграции, ORM/БД-сверка, права, импорт bundle (`reconciled=true`), повторный импорт/идемпотентность; `current-test-results/`.
- [x] Обновлена актуальная инвентаризация: `schema-inventory.csv` (1905), `schema-columns.csv` (733), `schema-tables.csv` (197), `migrations.csv` (17), `schema-object-counts.json`, `schema-diff-head-vs-local.csv` (180); исторические файлы сохранены в `historical/snapshot-1183cfc/`.
- [x] Обновлены сущности (35), связи (215: 192 FK + 23 implicit), ERD (строгий Mermaid-парсер), data-flows, business-rules, dependency-map.
- [x] Исправлена ошибка P-22 (86/311 NULL = 27,65%, 225 заполнено; текущий импорт 93/318); проверены все количественные утверждения → `quantitative-claims.csv` (75: 69 VERIFIED, 5 CORRECTED, 1 VERIFIED_FILE_CONTENT); исправлен ошибочный вывод о различии данных bundle (P-30).
- [x] Пересмотрены все 21 публичная + 4 исключённые проблемы; реестр переработан: 29 публичных проблем (0 P0, 6 P1, 19 P2, 4 P3), 7 категорий классификации, поля observation/impact/likelihood/scope/confidence/criticality_rationale/status_history; добавлены P-26…P-33; `problem-status-delta.csv`, `defects-and-fixes.csv`.
- [x] Перепроверено сопоставление с исследованием: 48 гипотез (финальные 25/13/10 и первая серия 19/7/22 раздельно), 87 сценариев (ID/критерии/статусы 55/29/2/1), пометка аналитического сопоставления; `evidence/research-mapping-summary.json`.
- [x] Проведено ревью всех 39 SQL-диагностик, созданы 15 контрольных тестов (8 PASS, 6 FAIL_KNOWN, 1 INFO_SCOPE_PARTIAL), `current-diagnostics/` (39 results, summary, methodology-review, reproductions).
- [x] Проведены тесты PG16: полный прогон 299 (279 passed/18 skipped/2 failed), повтор OSError-теста PASS, 9 skipped выполнены отдельно (6 repair + 3 prof-test) PASS → 289 passed, 1 дефект P-33, 9 skipped BLOCKED; frontend React 199/24 files, legacy 23; `current-test-results/`.
- [x] Усилен `verify_artifacts.py` (схемы/ID/ссылки/таблицы/колонки/FK/claims/SQL/Mermaid/source locators/checksums/hygiene/P0); созданы 17 негативных тестов + позитивный контроль (`verifier-negative-tests/`).
- [x] Переписан `reproduce_cluster_check.ps1` (PASS/FAIL/SKIP/BLOCKED, ownership, identity, revision/tables/objects, finally cleanup); 12/12 сценариев PASS (`current-test-results/cluster-script-tests.md`).
- [x] Созданы `evidence-coverage.csv` (40), `FINAL_REVIEW.md`, `GO-NO-GO.md`, `verifier-negative-tests/results.json`.
- [x] Обновлены `README.md`, `PROVENANCE.md`, `acceptance.md`, `coverage.md`, `REPRODUCE.md`, `EXCLUDED_MATERIALS.md`, `PROJECT_STATE.md`, `DECISIONS.md`, `OPEN_QUESTIONS.md`.
- [x] Финальная проверка public-safety/целостности, негативные тесты, свежий клон, публикация отдельного коммита в ветку `db-v2/stage-01-audit` без merge в main (выполняется на финальном шаге).

## 2. Ограничения / не выполнено
- [ ] Production-БД, backup/restore, RPO/RTO — BLOCKED (P-03, Q-001).
- [ ] Directus runtime/HTTP smoke, Playwright e2e, live DAM/PDF, classification snapshot, profile job — BLOCKED (9 skipped).
- [ ] P-33 (stale test expectations) — открыт, продукт не изменяется в рамках аудита.
- [ ] Классификация текущего bundle не импортирована (в bundle отсутствует).
- [ ] site-editor/sqladmin не запускались, автотестов в публичном repo нет; `defaults.json` отсутствует (P-31).
- [ ] Stage 02 — не начат.
