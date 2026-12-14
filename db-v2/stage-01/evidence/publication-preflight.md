# Publication preflight (Stage 01, public db-v2)

## 1. Полнота
- [x] `db-v2/stage-01/README.md`
- [x] `db-v2/stage-01/PROVENANCE.md`
- [x] `db-v2/stage-01/EXCLUDED_MATERIALS.md`
- [x] `db-v2/stage-01/REPRODUCE.md`
- [x] `db-v2/stage-01/acceptance.md`
- [x] `db-v2/stage-01/coverage.md`
- [x] `db-v2/stage-01/PROGRESS.md`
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
- [x] `db-v2/stage-01/evidence/schema-object-counts.json`
- [x] `db-v2/stage-01/evidence/schema-diff-head-vs-local.csv`
- [x] `db-v2/stage-01/evidence/pytest-baseline.log`
- [x] `db-v2/stage-01/evidence/vitest-baseline.log`
- [x] `db-v2/stage-01/evidence/web-test-baseline.log`
- [x] `db-v2/stage-01/evidence/bundle-validate-current.json`
- [x] `db-v2/stage-01/evidence/bundle-dryrun-current.json`
- [x] `db-v2/stage-01/evidence/research-stage07-verify.log`
- [x] `db-v2/stage-01/evidence/cluster-runs/README.md`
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
- `schema-inventory.csv`: 1887 строк — OK
- `schema-columns.csv`: 727 строк — OK
- `schema-tables.csv`: 196 строк — OK
- `migrations.csv`: 16 строк — OK
- `entities.csv`: 32 строк — OK
- `relationships.csv`: 211 строк — OK
- `problem-register.csv`: 21 строк — OK
- `research-mapping.csv`: 87 строк — OK
- `hypotheses-mapping.csv`: 48 строк — OK
- JSON-файлов валидно: 7

## 3. Относительные ссылки
- проверено относительных ссылок: 16; битых: 0

## 4. Секреты, PII, конфиденциальные литералы, дампы
- файлов проверено: 112; секретов: 0; PII: 0; конфиденциальных литералов: 0
- бинарных/дамповых файлов: 0; запрещённых имён: 0

## Итог
- Ошибок: 0
