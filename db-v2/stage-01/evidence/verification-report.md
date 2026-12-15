# Отчёт о проверке публичных артефактов Stage 01

- Система: `andromeda-academic@70d780f` / `d1f4c7a92b60`; исторический снимок `1183cfc` / `a419d3e81b7c`.
- Источник исходного кода для проверки локаторов: `<source-root>`.

## 1. Полнота
- [x] `stage-01/README.md`
- [x] `stage-01/PROVENANCE.md`
- [x] `stage-01/EXCLUDED_MATERIALS.md`
- [x] `stage-01/REPRODUCE.md`
- [x] `stage-01/acceptance.md`
- [x] `stage-01/coverage.md`
- [x] `stage-01/PROGRESS.md`
- [x] `stage-01/FINAL_REVIEW.md`
- [x] `stage-01/GO-NO-GO.md`
- [x] `stage-01/current-version-delta.md`
- [x] `stage-01/quantitative-claims.csv`
- [x] `stage-01/problem-status-delta.csv`
- [x] `stage-01/evidence-coverage.csv`
- [x] `stage-01/defects-and-fixes.csv`
- [x] `stage-01/schema-inventory.csv`
- [x] `stage-01/schema-columns.csv`
- [x] `stage-01/schema-tables.csv`
- [x] `stage-01/migrations.csv`
- [x] `stage-01/entities.csv`
- [x] `stage-01/relationships.csv`
- [x] `stage-01/problem-register.csv`
- [x] `stage-01/research-mapping.csv`
- [x] `stage-01/hypotheses-mapping.csv`
- [x] `stage-01/data-flows.md`
- [x] `stage-01/business-rules.md`
- [x] `stage-01/dependency-map.md`
- [x] `stage-01/as-is-erd.mmd`
- [x] `stage-01/implicit-relationships.mmd`
- [x] `stage-01/data-quality/queries.sql`
- [x] `stage-01/data-quality/diagnostics-summary.md`
- [x] `stage-01/data-quality/bundle-vs-snapshot.md`
- [x] `stage-01/data-quality/results-index.json`
- [x] `stage-01/current-diagnostics/queries.sql`
- [x] `stage-01/current-diagnostics/diagnostics-summary.md`
- [x] `stage-01/current-diagnostics/results-index.json`
- [x] `stage-01/current-diagnostics/methodology-review.md`
- [x] `stage-01/current-diagnostics/sql-control-tests/sql_control_tests.py`
- [x] `stage-01/current-diagnostics/sql-control-tests/sql-control-test-results.json`
- [x] `stage-01/current-diagnostics/sql-control-tests/README.md`
- [x] `stage-01/current-diagnostics/reproductions/prof-test-reproductions.txt`
- [x] `stage-01/current-test-results/README.md`
- [x] `stage-01/current-test-results/bundle-validate-current.json`
- [x] `stage-01/current-test-results/bundle-dryrun-current.json`
- [x] `stage-01/current-test-results/bundle-import-commit-report.json`
- [x] `stage-01/current-test-results/bundle-counts.json`
- [x] `stage-01/current-test-results/prof-test-snapshot-header.json`
- [x] `stage-01/current-test-results/pytest-pg16.log`
- [x] `stage-01/current-test-results/vitest-current.log`
- [x] `stage-01/current-test-results/legacy-test-current.log`
- [x] `stage-01/verifier-negative-tests/README.md`
- [x] `stage-01/verifier-negative-tests/results.json`
- [x] `stage-01/historical/README.md`
- [x] `stage-01/historical/snapshot-1183cfc/schema-inventory.csv`
- [x] `stage-01/historical/snapshot-1183cfc/problem-register.csv`
- [x] `stage-01/evidence/schema-object-counts.json`
- [x] `stage-01/evidence/schema-diff-head-vs-local.csv`
- [x] `stage-01/evidence/source-locators.csv`
- [x] `stage-01/evidence/checksums.sha256`
- [x] `stage-01/evidence/cluster-runs/README.md`
- [x] `stage-01/evidence/research-mapping-summary.json`
- [x] `stage-01/evidence/verification-report.md`
- [x] `stage-01/evidence/publication-preflight.md`
- [x] `stage-01/evidence/tools/verify_artifacts.py`
- [x] `stage-01/evidence/tools/publication_preflight.py`
- [x] `stage-01/evidence/tools/reproduce_cluster_check.ps1`
- [x] `db-v2/README.md`
- [x] `db-v2/AGENTS.md`
- [x] `db-v2/PROJECT_STATE.md`
- [x] `db-v2/DECISIONS.md`
- [x] `db-v2/OPEN_QUESTIONS.md`

## 2. CSV/JSON: схемы, ID, строки
- `schema-inventory.csv`: 1905 строк, колонок 17 — OK
- `schema-columns.csv`: 733 строк, колонок 10 — OK
- `schema-tables.csv`: 197 строк, колонок 17 — OK
- `migrations.csv`: 17 строк, колонок 8 — OK
- `entities.csv`: 35 строк, колонок 11 — OK
- `relationships.csv`: 215 строк, колонок 14 — OK
- `problem-register.csv`: 29 строк, колонок 24 — OK
- `research-mapping.csv`: 87 строк, колонок 16 — OK
- `hypotheses-mapping.csv`: 48 строк, колонок 13 — OK
- `quantitative-claims.csv`: 75 строк, колонок 12 — OK
- `problem-status-delta.csv`: 33 строк, колонок 9 — OK
- `evidence-coverage.csv`: 40 строк, колонок 11 — OK
- `defects-and-fixes.csv`: 18 строк, колонок 7 — OK

## 3. Схема, счётчики и ревизии
- таблиц/колонок/связей: 83/733/215; ревизия d1f4c7a92b60

## 4. Проблемы, сопоставление, количественные утверждения
- P0-проблемы: 0 (обосновано: нет доказанного сценария немедленной потери production)
- проблем: 29; сценариев: 87; гипотез: 48; количественных утверждений: 75

## 5. Относительные ссылки
- проверено ссылок: 191; битых: 0

## 6. Mermaid ER (строгий парсер)
- `as-is-erd.mmd`: OK
- `implicit-relationships.mmd`: OK

## 7. Локаторы исходного кода
- source-root: проверено локаторов 35/35

## 8. Контрольные суммы
- файлов в манифесте: 201; проверено: 201

## 9. Гигиена публичной поставки
- файлов проверено: 201; секретов: 0; PII: 0; чувствительных литералов: 0; бинарных/дамповых: 0

## Итог
- Ошибок: 0
