# Publication preflight (Stage 01, public db-v2)

## 1. Полнота
- [x] `db-v2/stage-01/README.md`
- [x] `db-v2/stage-01/PROVENANCE.md`
- [x] `db-v2/stage-01/EXCLUDED_MATERIALS.md`
- [x] `db-v2/stage-01/REPRODUCE.md`
- [x] `db-v2/stage-01/acceptance.md`
- [x] `db-v2/stage-01/coverage.md`
- [x] `db-v2/stage-01/PROGRESS.md`
- [x] `db-v2/stage-01/FINAL_REVIEW.md`
- [x] `db-v2/stage-01/GO-NO-GO.md`
- [x] `db-v2/stage-01/current-version-delta.md`
- [x] `db-v2/stage-01/quantitative-claims.csv`
- [x] `db-v2/stage-01/problem-status-delta.csv`
- [x] `db-v2/stage-01/evidence-coverage.csv`
- [x] `db-v2/stage-01/defects-and-fixes.csv`
- [x] `db-v2/stage-01/schema-inventory.csv`
- [x] `db-v2/stage-01/schema-columns.csv`
- [x] `db-v2/stage-01/schema-tables.csv`
- [x] `db-v2/stage-01/migrations.csv`
- [x] `db-v2/stage-01/entities.csv`
- [x] `db-v2/stage-01/relationships.csv`
- [x] `db-v2/stage-01/problem-register.csv`
- [x] `db-v2/stage-01/research-mapping.csv`
- [x] `db-v2/stage-01/hypotheses-mapping.csv`
- [x] `db-v2/stage-01/data-flows.md`
- [x] `db-v2/stage-01/business-rules.md`
- [x] `db-v2/stage-01/dependency-map.md`
- [x] `db-v2/stage-01/as-is-erd.mmd`
- [x] `db-v2/stage-01/implicit-relationships.mmd`
- [x] `db-v2/stage-01/data-quality/queries.sql`
- [x] `db-v2/stage-01/data-quality/diagnostics-summary.md`
- [x] `db-v2/stage-01/data-quality/bundle-vs-snapshot.md`
- [x] `db-v2/stage-01/data-quality/results/DQ02.csv`
- [x] `db-v2/stage-01/data-quality/results/DQ14.csv`
- [x] `db-v2/stage-01/data-quality/results/DQ50.csv`
- [x] `db-v2/stage-01/current-diagnostics/queries.sql`
- [x] `db-v2/stage-01/current-diagnostics/diagnostics-summary.md`
- [x] `db-v2/stage-01/current-diagnostics/results-index.json`
- [x] `db-v2/stage-01/current-diagnostics/methodology-review.md`
- [x] `db-v2/stage-01/current-diagnostics/sql-control-tests/sql_control_tests.py`
- [x] `db-v2/stage-01/current-diagnostics/sql-control-tests/sql-control-test-results.json`
- [x] `db-v2/stage-01/current-diagnostics/reproductions/prof-test-reproductions.txt`
- [x] `db-v2/stage-01/current-test-results/README.md`
- [x] `db-v2/stage-01/current-test-results/bundle-validate-current.json`
- [x] `db-v2/stage-01/current-test-results/bundle-dryrun-current.json`
- [x] `db-v2/stage-01/current-test-results/bundle-import-commit-report.json`
- [x] `db-v2/stage-01/current-test-results/bundle-counts.json`
- [x] `db-v2/stage-01/current-test-results/prof-test-snapshot-header.json`
- [x] `db-v2/stage-01/current-test-results/pytest-pg16.log`
- [x] `db-v2/stage-01/current-test-results/vitest-current.log`
- [x] `db-v2/stage-01/current-test-results/legacy-test-current.log`
- [x] `db-v2/stage-01/verifier-negative-tests/README.md`
- [x] `db-v2/stage-01/verifier-negative-tests/results.json`
- [x] `db-v2/stage-01/historical/README.md`
- [x] `db-v2/stage-01/historical/snapshot-1183cfc/schema-inventory.csv`
- [x] `db-v2/stage-01/historical/snapshot-1183cfc/problem-register.csv`
- [x] `db-v2/stage-01/evidence/schema-object-counts.json`
- [x] `db-v2/stage-01/evidence/schema-diff-head-vs-local.csv`
- [x] `db-v2/stage-01/evidence/source-locators.csv`
- [x] `db-v2/stage-01/evidence/checksums.sha256`
- [x] `db-v2/stage-01/evidence/cluster-runs/README.md`
- [x] `db-v2/stage-01/evidence/research-mapping-summary.json`
- [x] `db-v2/stage-01/evidence/pytest-baseline.log`
- [x] `db-v2/stage-01/evidence/vitest-baseline.log`
- [x] `db-v2/stage-01/evidence/web-test-baseline.log`
- [x] `db-v2/stage-01/evidence/bundle-validate-current.json`
- [x] `db-v2/stage-01/evidence/bundle-dryrun-current.json`
- [x] `db-v2/stage-01/evidence/research-stage07-verify.log`
- [x] `db-v2/stage-01/evidence/cluster-runs/failed-attempts.md`
- [x] `db-v2/stage-01/evidence/cluster-runs/successful-rerun-20261215-011128.log`
- [x] `db-v2/stage-01/evidence/harness-failures/README.md`
- [x] `db-v2/stage-01/evidence/verification-report.md`
- [x] `db-v2/stage-01/evidence/tools/reproduce_cluster_check.ps1`
- [x] `db-v2/stage-01/evidence/tools/verify_artifacts.py`
- [x] `db-v2/stage-01/evidence/tools/publication_preflight.py`
- [x] `db-v2/README.md`
- [x] `db-v2/AGENTS.md`
- [x] `db-v2/PROJECT_STATE.md`
- [x] `db-v2/DECISIONS.md`
- [x] `db-v2/OPEN_QUESTIONS.md`
- [x] ссылка на `db-v2/` в корневом `README.md`
- research stages 01–11 присутствуют: True

## 2. CSV/JSON
- `schema-inventory.csv`: 1905 строк — OK
- `schema-columns.csv`: 733 строк — OK
- `schema-tables.csv`: 197 строк — OK
- `migrations.csv`: 17 строк — OK
- `entities.csv`: 35 строк — OK
- `relationships.csv`: 215 строк — OK
- `problem-register.csv`: 29 строк — OK
- `research-mapping.csv`: 87 строк — OK
- `hypotheses-mapping.csv`: 48 строк — OK
- JSON-файлов валидно: 19

## 3. Относительные ссылки
- проверено относительных ссылок: 25; битых: 0

## 4. Секреты, PII, конфиденциальные литералы, дампы
- файлов проверено: 207; секретов: 0; PII: 0; конфиденциальных литералов: 0
- бинарных/дамповых файлов: 0; запрещённых имён: 0

## Итог
- Ошибок: 0
