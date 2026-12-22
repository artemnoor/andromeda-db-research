# Stage 03 / 03.1 — воспроизведение

## 1. Требования
- Python 3.11 (проверено 3.11.9), `pytest`, `jsonschema`, `hypothesis` (для Stage02 regression), `openpyxl`, `PyMuPDF` (для Stage02 source-check).
- PostgreSQL binaries для опционального прототипа: целевой/проверенный Stage 03.1 — PostgreSQL 16.12 (`PG_BIN` указывает на bin 16.12; server_version записывается в результаты); прототип создаёт/удаляет собственный временный кластер и не использует production или чужие кластеры. Historical Stage03 PG17 smoke сохранён отдельно и не выдаётся за PG16.
- Публичный checkout продукта `artemnoor/andromeda` `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`) — только для Stage02 real-data тестов; university docs (ИТМО xlsx, УрФУ pdf) — для source-check.
- Stage 03 не требует изменений продукта/БД.

## 2. Восстановление состояния
```powershell
git clone https://github.com/artemnoor/andromeda-db-research.git
cd andromeda-db-research
git checkout db-v2/stage-03-logical-architecture   # база Stage02 57d023dcbe33d27999d93624cdde00a0b5060d3e
cd db-v2/stage-03
$env:PYTHONUTF8='1'; $env:PYTHONIOENCODING='utf-8'
```

## 3. Сборка/валидация логической модели
```powershell
python validation/build_stage03.py
python validation/build_contracts.py
python validation/build_research_scenario_mapping.py
python validation/fixture_refs.py
python validation/build_stage031_artifacts.py
python validation/validate_logical_model.py --output raw-results/logical-model-validation.json
# ожидаемо: {"ok": true, "issues": [], "issue_count": 0, counts 16/101/207/96/50/66/29/48/20/24/42}
# build_stage03.py counts: 16 modules/101 components/207 logical relationships/1202 attribute rows
```

## 4. Quality gate Stage 02 (без изменения исторических файлов)
```powershell
cd ..\stage-02
python validation/validate_model.py --json
python validation/checksums.py --verify
$env:ANDROMEDA_PRODUCT_ROOT='<public andromeda checkout @70d780f>'
$env:ANDROMEDA_UNIVERSITY_DOCS='<folder with itmo_ai360_plan.xlsx + urfu_biology_plan_00113713.pdf>'
python -m pytest tests -q --junitxml=..\stage-03\raw-results\stage02-quality-gate-pytest-reproduced.xml
# ожидаемо: 334 passed, 0 failed, 0 skipped (с product+docs); без переменных real/source тесты skip (не PASS)
```
Исторический `stage-02/raw-results/pytest.txt` (311) не изменялся; новый журнал Stage03 сохраняется отдельно.

## 5. Тесты Stage 03, негативные тесты, мутации
```powershell
cd ..\stage-03
python -m pytest tests -q --junitxml=raw-results/stage03-full-pytest.xml
# ожидаемо: 167 passed (A-F temporal/receipt/completeness/publication/access/idempotency/identity/extensions/contracts + guard + Stage02 regression + 41 validator negative)
python validation/mutation_testing.py
# ожидаемо: 35/35 killed (20 старых + 15 новых M21-M35); raw-results/mutation-testing/
python validation/build_stage031_artifacts.py   # обновить canonical-ownership/invariant-test-coverage/mutation-classification/counterexamples/defects
```

## 6. Изолированный PostgreSQL 16.12 prototype (не production/final schema/parity)
```powershell
$env:PG_BIN='<путь к bin PostgreSQL 16.12>'
# при не-ASCII пути TEMP на Windows задайте собственный ASCII-каталог для временного кластера:
$env:ANDROMEDA_STAGE03_PG_TMP='<ascii-temp-dir>'
python prototypes/pg_smoke.py
# создаёт собственный временный кластер на свободном порту, применяет prototypes/pg_smoke_schema.sql,
# 18 проверок (включая concurrency T14-T17), сохраняет raw-results/prototypes/pg-smoke-results.json
# и pg-smoke-raw.log (sanitized), удаляет кластер; НЕ трогает чужие кластеры
# ожидаемо: postgres_version=16.12, checks_total=18, checks_ok=18, checks_failed=0, errors=[]
```
Сохраняются все неуспешные/исторические результаты: `raw-results/prototypes/pg-smoke-results-attempt1-failed.json` (Stage03 11/13; D-13/D-14), `pg-smoke-attempt1-stage031-failed.txt` (Stage03.1 attempt1 15/18), `pg-smoke-results-stage03-pg17.json`/`pg-smoke-raw-stage03-pg17.log` (historical PG17 smoke).

## 7. Preflight, checksums, evidence index
```powershell
python validation/build_evidence_index.py
python validation/preflight.py          # required artifacts, JSON/CSV/Mermaid, links, secrets/local paths; raw-results/preflight.json (новые artifacts включены)
python validation/checksums.py --write
python validation/checksums.py --verify # ожидаемо: checksum errors: 0
```
> `preflight.py` and `checksums.py` запускаются после финальных прогонов/санитизации логов; checksums.sha256 — авторитетный манифест целостности всех файлов Stage03.

## 8. Проверка ветки на свежем клоне
```powershell
git clone --branch db-v2/stage-03-logical-architecture https://github.com/artemnoor/andromeda-db-research.git fresh-check
cd fresh-check\db-v2\stage-03
python validation/checksums.py --verify
python validation/validate_logical_model.py --quiet
```
Сырые фикстуры/документы продукта/большие бинарники/секреты не входят в публичный пакет; Stage01/Stage02/исследование не изменялись.
