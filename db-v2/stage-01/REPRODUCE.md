# Stage 01 — Воспроизведение проверок (публичная редакция)

> Production не используется; секреты/`.env` продукта не читаются и не публикуются. Пути ниже — плейсхолдеры (`<repo>`, `<andromeda-checkout>`, `<local-pg16>`, `<temp-*>`). Все примеры проверены на локальном PostgreSQL 16.12; даты/версии зафиксированы в `current-test-results/`.

## 1. Проверка целостности публичного пакета (без БД и без кода продукта)

Требуется Python 3.11+ (стандартная библиотека). Из корня репозитория `andromeda-db-research`:

```bash
python db-v2/stage-01/evidence/tools/verify_artifacts.py
python db-v2/stage-01/evidence/tools/publication_preflight.py
```

Ожидается `ERRORS=0` / `EXIT=0`. Для полной проверки локаторов исходного кода нужен локальный checkout публичной Андромеды на `70d780f`:

```bash
python db-v2/stage-01/evidence/tools/verify_artifacts.py --source-root <andromeda-checkout>
```

Без `--source-root` верификатор честно печатает `BLOCKED_SOURCE_NOT_INCLUDED` (не PASS) для 35 локаторов; остальные проверки выполняются. Проверяются: полнота, CSV/JSON схемы, ID/дубли/ссылочная целостность (таблицы/колонки/FK/проблемы/гипотезы/сценарии), счётчики схемы и цепочка ревизий, 75 количественных утверждений против CSV/JSON/SQL-результатов, `results-index.json`, относительные ссылки, строгий Mermaid ER-парсер, source locators (файлы/строки/фрагменты/функции/классы), `checksums.sha256`, отсутствие секретов/PII/дампов/чувствительных литералов, запрет неподтверждённых P0.

Негативные тесты верификатора (17 повреждений + позитивный контроль):

```bash
python db-v2/stage-01/evidence/tools/test_verifier_negative.py --source-root <andromeda-checkout> --out-dir db-v2/stage-01/verifier-negative-tests
```

Ожидается `negative tests: 18/18` (17 негативных + CTRL-POS). Результаты перезаписываются в `verifier-negative-tests/`. Контрольные суммы пересоздаются только после финальных правок: `python db-v2/stage-01/evidence/tools/generate_checksums.py`.

## 2. Проверка происхождения и данных

- Публичный продукт: `https://github.com/artemnoor/andromeda`, commit `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`), 17 миграций, head `d1f4c7a92b60`.
- Исторический снимок: commit `1183cfcdee9e6673824702daddf6d68b12d897a8` (16 миграций, head `a419d3e81b7c`); 16/16 файлов миграций совпадают с публичными после LF-нормализации.
- Bundle `backend/data/bmstu-2026`: 22 024 строки data JSONL, 551 source artifact, 560 manual_review; `validation_report.json` содержит устаревшие 21 918/498 (P-30). Данные `1183cfc` и `70d780f` идентичны после CRLF→LF; digest `1b44c9ec…`→`296d966d…`.
- Snapshot профтеста `frontend/public/data/prof-test-profile-snapshot.json`: release_key `8431e244…` vs bundle `296d966d…`, 130/22 vs 127 parsed/25 unavailable (P-21).

```bash
git clone --depth 1 --branch v1.0.1 https://github.com/artemnoor/andromeda.git <andromeda-checkout>
# сверить 16 старых миграций и d1f4c7a92b60 с migrations.csv/PROVENANCE.md
# независимый подсчёт строк: current-test-results/bundle-counts.json
```

## 3. PostgreSQL 16: схема с нуля, импорт, права

Пример для локального изолированного кластера (ASCII-путь рекомендуется на Windows; никогда не production):

```powershell
$pg = '<local-pg16>\bin'
& "$pg\initdb.exe" -D '<temp-pgdata>' -U andromeda_test --auth-host=scram-sha-256 --pwfile=<pwfile> -E UTF8 --no-locale
# добавить port=55433, listen_addresses='127.0.0.1'
& "$pg\pg_ctl.exe" -D '<temp-pgdata>' -l '<temp-log>' start
& "$pg\psql.exe" -h 127.0.0.1 -p 55433 -U andromeda_test -d postgres -c "CREATE DATABASE academic_data_audit_dev;"
```

Из `backend/` публичного продукта с его Python-окружением (`uv sync --locked --all-packages --group dev --no-editable`). Пароль локальной тестовой роли передаётся через локальный `PGPASSWORD`/секрет и в публичный пакет не входит:

```powershell
$env:PGPASSWORD = '<local-password>'
$env:ACADEMIC_DATA_ENV = 'development'
$env:ACADEMIC_DATA_DATABASE_URL = 'postgresql+psycopg://andromeda_test@127.0.0.1:55433/academic_data_audit_dev'
uv run --package andromeda-api academic-data db upgrade       # ожидается schema_revision=d1f4c7a92b60
uv run --package andromeda-api academic-data db check         # postgres_major=16
uv run --package andromeda-api academic-data bundle validate --input data/bmstu-2026 --output <out>/validate.json
uv run --package andromeda-api academic-data bundle import --input data/bmstu-2026 --dry-run --output <out>/dryrun.json
uv run --package andromeda-api academic-data bundle import --input data/bmstu-2026 --commit --output <out>/import.json
```

Ожидания: validate `valid=true`, errors 0, warnings 1, counts 22 024/551/560; dry-run `database_connection_opened=false`; commit `reconciled=true`; повторный импорт того же bundle — `no_op`. Права ролей проверяются запросами `has_table_privilege`/`has_function_privilege` (см. `current-test-results/pg16-privileges.json`): runtime SELECT 65, DML только 4 proposal-таблицы, `prof_test_saved_results` недоступна, EXECUTE 2 функций только runtime.

## 4. SQL-диагностика и контрольные наборы

```powershell
$env:AUDIT_LOCAL_DB_DSN = 'postgresql://andromeda_test@127.0.0.1:55433/academic_data_audit_dev'
python db-v2/stage-01/data-quality/run_local_db_diagnostics.py
# Для current-diagnostics использован тот же скрипт, запущенный во временной копии;
# исторические data-quality/ результаты v3 не перезаписываются.
```

Контрольные SQL-наборы (одноразовая БД, схема public пересоздаётся на каждый тест):

```powershell
& "$pg\createdb.exe" -h 127.0.0.1 -p 55433 -U andromeda_test academic_data_controls
$env:AUDIT_CONTROL_DB_DSN = 'postgresql://andromeda_test@127.0.0.1:55433/academic_data_controls'
python db-v2/stage-01/current-diagnostics/sql-control-tests/sql_control_tests.py
```

Ожидается 15 сценариев: 8 PASS, 6 FAIL_KNOWN (DQ02/DQ13 multi-release, DQ14 open, DQ21 aliases, DQ51 NOT IN/NULL, DQ70 ON UPDATE), 1 INFO_SCOPE_PARTIAL (DQ72). Методологическое ревью всех 39 запросов — `current-diagnostics/methodology-review.md`.

## 5. Тесты продукта `v1.0.1` (PG16)

```powershell
cd <andromeda-checkout>\backend
$env:ACADEMIC_DATA_ENV = 'test'
$env:ACADEMIC_DATA_DATABASE_URL = 'postgresql+psycopg://andromeda_test@127.0.0.1:55433/academic_data_test'
# создать academic_data_test (пустую) и выполнить db upgrade
uv run --env-file .env pytest -q
```

Фактический результат полного прогона: 279 passed, 18 skipped, 2 failed (P-33 stale counts + один OSError No space left on device); повтор упавшего по диску теста — PASS. Отдельные пропущенные наборы:

```powershell
# prof-test results (3 теста) — отдельная одноразовая БД academic_prof_test_audit_dev
$env:PROF_TEST_RESULTS_DATABASE_URL = 'postgresql+psycopg://andromeda_test@127.0.0.1:55433/academic_prof_test_audit_dev'
uv run pytest services/api/tests/test_prof_test_results_postgres.py -v

# classification repair PostgreSQL (6 тестов) — academic_data_test (тест пересоздаёт схему)
$env:ANDROMEDA_REPAIR_IT = '1'
$env:ANDROMEDA_REPAIR_IT_DATABASE_URL = $env:ACADEMIC_DATA_DATABASE_URL
uv run pytest services/api/tests/test_classification_repair_postgres.py -v
```

Frontend:

```powershell
cd <andromeda-checkout>\frontend
npm ci; npm test                       # ожидается 199 passed / 24 files
cd legacy; npm ci; npm test            # ожидается 23 passed
```

Подробная матрица всех 18 skipped (9 выполнены отдельно; 9 BLOCKED с причинами) — `current-test-results/README.md`. Playwright e2e/Directus runtime/live DAM/PDF/classification snapshot/profile job не запускались.

## 6. Безопасное воспроизведение кластеров (`reproduce_cluster_check.ps1`)

Скрипт проверяет: readiness порта, PostgreSQL major, instance identity (`pg_control_system()`/`pg_controldata`), БД/роль, Alembic revision, число public base-таблиц, обязательные объекты; различает **PASS / FAIL / SKIP / BLOCKED** (exit 0/1/2/3); запускает и останавливает **только собственные** кластеры (finally-cleanup при исключениях). Отсутствие настроенных кластеров — `SKIP` (exit 2), не PASS; уже работающий кластер не останавливается (`SKIP ... not owned`).

```powershell
$env:PGBIN = '<local-pg16>\bin'
$env:AUDIT_LOCAL_CLUSTER_DIR = '<stopped-local-cluster-dir>'
$env:AUDIT_TEMP_CLUSTER_DIR  = '<stopped-temp-cluster-dir>'
$env:AUDIT_LOCAL_PORT = '55432'; $env:AUDIT_TEMP_PORT = '55435'
$env:AUDIT_LOCAL_DB = 'academic_data_2026_dev'; $env:AUDIT_TEMP_DB = 'audit_schema_dev'
$env:AUDIT_LOCAL_USER = 'reader'; $env:AUDIT_TEMP_USER = 'postgres'
$env:AUDIT_LOCAL_REVISION = 'de41afbb52c8'; $env:AUDIT_TEMP_REVISION = 'a419d3e81b7c'
$env:AUDIT_LOCAL_TABLES = '76'; $env:AUDIT_TEMP_TABLES = '82'
$env:AUDIT_EXPECTED_PG_MAJOR = '16'
powershell -NoProfile -ExecutionPolicy Bypass -File .\db-v2\stage-01\evidence\tools\reproduce_cluster_check.ps1
```

Для проверки текущего PG16-импорта `70d780f` задайте соответствующие параметры (`AUDIT_LOCAL_REVISION=d1f4c7a92b60`, `AUDIT_LOCAL_TABLES=83`, `AUDIT_LOCAL_DB=academic_data_audit_dev`, `AUDIT_LOCAL_USER=andromeda_test`, `AUDIT_LOCAL_REQUIRED_TABLES=data_releases,active_data_release,prof_test_saved_results,academic_data_alembic_version`). Негативные/позитивные сценарии и результаты (12/12 PASS) — `current-test-results/cluster-script-tests.md`, `cluster-script-test-results.json`.

## 7. Проверка исследования stage-07

```bash
cd stage-07
python code/verify_results.py
```

Ожидается `EXIT=0`. Важно: скрипт печатает статусы первой серии гипотез **19/7/22** (`experiments.csv`); итоговые статусы после retest 7.2 — **25/13/10** (`current.csv`, отражены в `hypotheses-mapping.csv`). Статусы 87 сценариев — 55/29/2/1 (`checks7.csv`).

## 8. Ограничения воспроизведения

- Исходный код продукта, локальные БД/дампы и `.env` в публичный репозиторий не входят; для полного воспроизведения нужны локальный checkout `70d780f` и одноразовый PostgreSQL 16.
- Production-проверки, backup/restore, Directus runtime, Playwright e2e и live-источники недоступны/не выполнялись.
- P-33 (stale test expectations) не исправлялся — продукт не изменяется в рамках аудита.
- Часть исходных материалов исключена (`EXCLUDED_MATERIALS.md`); EVC-040 фиксирует локальные/исключённые ссылки.
