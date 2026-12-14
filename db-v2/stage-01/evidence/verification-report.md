# Отчёт о проверке публичных артефактов Stage 01

## 1. Полнота
- [x] `stage-01/README.md`
- [x] `stage-01/PROVENANCE.md`
- [x] `stage-01/EXCLUDED_MATERIALS.md`
- [x] `stage-01/REPRODUCE.md`
- [x] `stage-01/acceptance.md`
- [x] `stage-01/coverage.md`
- [x] `stage-01/PROGRESS.md`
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
- [x] `stage-01/evidence/schema-object-counts.json`
- [x] `stage-01/evidence/schema-diff-head-vs-local.csv`
- [x] `stage-01/evidence/cluster-runs/README.md`
- [x] `stage-01/evidence/cluster-runs/successful-rerun-20261215-011128.log`
- [x] `stage-01/evidence/harness-failures/README.md`
- [x] `stage-01/evidence/verification-report.md`
- [x] `stage-01/evidence/publication-preflight.md`
- [x] `stage-01/evidence/tools/verify_artifacts.py`
- [x] `stage-01/evidence/tools/publication_preflight.py`
- [x] `db-v2/README.md`
- [x] `db-v2/AGENTS.md`
- [x] `db-v2/PROJECT_STATE.md`
- [x] `db-v2/DECISIONS.md`
- [x] `db-v2/OPEN_QUESTIONS.md`

## 2. CSV и JSON
- `schema-inventory.csv`: 1887 строк (ожидается 1887) OK
- `schema-columns.csv`: 727 строк (ожидается 727) OK
- `schema-tables.csv`: 196 строк (ожидается 196) OK
- `entities.csv`: 32 строк (ожидается 32) OK
- `relationships.csv`: 211 строк (ожидается 211) OK
- `problem-register.csv`: 21 строк (ожидается 21) OK
- `research-mapping.csv`: 87 строк (ожидается 87) OK
- `hypotheses-mapping.csv`: 48 строк (ожидается 48) OK
- `migrations.csv`: 16 строк (ожидается 16) OK
- JSON-файлов валидно: 7

## 3. Сверка счётчиков схемы
- `table`: inventory=82, counts=82 OK
- `column`: inventory=727, counts=727 OK
- `constraint`: inventory=575, counts=575 OK
- `index`: inventory=339, counts=339 OK
- `trigger`: inventory=19, counts=19 OK
- `function`: inventory=7, counts=7 OK
- `role`: inventory=4, counts=4 OK
- `migration`: inventory=16, counts=16 OK
- `view`: inventory=57, counts=57 OK
- `read_model_table`: inventory=57, counts=57 OK
- `schema`: inventory=4, counts=4 OK

## 4. Сопоставление и ссылки на проблемы
- проблем: 21; сценариев: 87; гипотез: 48

## 5. Относительные ссылки
- проверено ссылок: 118; битых: 0

## 6. Mermaid
- `as-is-erd.mmd`: базовая проверка OK
- `implicit-relationships.mmd`: базовая проверка OK

## 7. Гигиена публичной поставки
- файлов проверено: 112; секретов: 0; PII: 0; конфиденциальных литералов: 0

## Итог
- Ошибок: 0
