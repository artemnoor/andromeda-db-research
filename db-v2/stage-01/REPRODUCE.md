# Stage 01 — Инструкция по воспроизведению проверок

> Проверки безопасные: production не используется, секреты/`.env` не читаются, данные не изменяются. В публичной ветке локальные пути заменены плейсхолдерами (`<audited-repo>`, `<local-db-cluster>`, `<temp-head-cluster>`). Для проверки артефактов исходный код продукта не требуется.

## 1. Проверка целостности публичного пакета (без БД и без кода продукта)

Требуется Python 3.11+ (только стандартная библиотека). Из корня репозитория:

```bash
python db-v2/stage-01/evidence/tools/verify_artifacts.py
python db-v2/stage-01/evidence/tools/publication_preflight.py
```

Ожидается `EXIT=0`; отчёты обновляются в:

- `db-v2/stage-01/evidence/verification-report.md`
- `db-v2/stage-01/evidence/publication-preflight.md`

Скрипты проверяют: полноту обязательных файлов, парсинг CSV/JSON, уникальность ID, совпадение счётчиков с `schema-object-counts.json`, 87 сценариев/48 гипотез, ссылки на проблемы, относительные ссылки Markdown, наличие ключевых файлов/функций (в публичном пакете — по артефактам и публичным путям), Mermaid-структуру, отсутствие секретов, PII, дампов/БД и конфиденциальных маркеров.

## 2. Проверка происхождения публичной Андромеды

Публичный репозиторий продукта: `https://github.com/artemnoor/andromeda` (ветка `main`, проверочный commit `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`, тег `v1.0.1`). Сверка из `PROVENANCE.md`: все 16 миграций проверенного снимка (`1183cfcdee9e6673824702daddf6d68b12d897a8`) совпадают по SHA-256 (с нормализацией CRLF→LF), добавлена миграция `d1f4c7a92b60_add_prof_test_saved_results`.

```bash
git clone --depth 1 --branch v1.0.1 https://github.com/artemnoor/andromeda.git <public-andromeda>
# сравнить backend/packages/db/migrations/versions с перечнем в migrations.csv (16 общих файлов)
```

## 3. Повторный запуск локальных кластеров (при наличии снимка/кластера)

Скрипт `evidence/tools/reproduce_cluster_check.ps1` безопасно стартует локальные кластеры, ждёт готовности, выполняет read-only SELECT и останавливает их. Пути задаются через переменные окружения:

```powershell
$env:AUDIT_LOCAL_CLUSTER_DIR = '<local-db-cluster>'
$env:AUDIT_TEMP_CLUSTER_DIR  = '<temp-head-cluster>'
powershell -NoProfile -ExecutionPolicy Bypass -File .\db-v2\stage-01\evidence\tools\reproduce_cluster_check.ps1
```

Ожидаемые результаты (см. очищенный журнал `evidence/cluster-runs/successful-rerun-20261215-011128.log`):

- локальная копия: `academic_data_2026_dev`, PostgreSQL 17.4, ревизия `de41afbb52c8`, 76 public-таблиц;
- временный head-кластер: `audit_schema_dev`, PostgreSQL 17.4, ревизия `a419d3e81b7c`, 82 public-таблицы;
- `FINAL_EXIT local=0 temp=0`, оба кластера остановлены.

Неуспешные попытки сохранены в очищенном виде в `evidence/cluster-runs/` (см. `failed-attempts.md`, `README.md`).

## 4. Метаданные и SQL-диагностика (при наличии локальной read-only копии схемы/снимка)

Извлечение метаданных PostgreSQL (read-only SELECT):

```bash
python db-v2/stage-01/evidence/tools/extract_pg_metadata.py \
  "postgresql://reader@127.0.0.1:<port>/academic_data_2026_dev" \
  db-v2/stage-01/data-quality/local-db-metadata.json
```

39 диагностических запросов:

```bash
$env:AUDIT_LOCAL_DB_DSN = "postgresql://reader@127.0.0.1:<port>/academic_data_2026_dev"
python db-v2/stage-01/data-quality/run_local_db_diagnostics.py
```

Требуется Python-пакет `psycopg` и read-only роль. Скрипт выполняет SELECT в READ ONLY транзакции и перезаписывает `data-quality/results/` и `diagnostics-summary.md`. SQL-запросы также можно выполнять вручную в `psql` (см. `data-quality/queries.sql`).

## 5. Head-схема на одноразовом кластере PG17 (только локально)

Сервис проверяет PostgreSQL 16; для диагностического получения head-схемы `a419d3e81b7c` на одноразовом PG17 используется `evidence/tools/apply_head_migrations_pg17.py`, который обходит проверку версии только в памяти и отказывается работать с иным DSN, кроме локального `127.0.0.1:55435/audit_schema_dev`. **Никогда не запускать на production.**

```powershell
# Из корня проверяемого снимка <audited-repo> с его Python-окружением
$env:ACADEMIC_DATA_ENV = 'development'
$env:ACADEMIC_DATA_DATABASE_URL = 'postgresql+psycopg://postgres@127.0.0.1:55435/audit_schema_dev'
python <path-to>/apply_head_migrations_pg17.py
```

Ожидается `MIGRATION_OK revision= a419d3e81b7c`. После этого:

```bash
python db-v2/stage-01/evidence/tools/extract_pg_metadata.py \
  "postgresql://postgres@127.0.0.1:55435/audit_schema_dev" \
  db-v2/stage-01/evidence/schema-head-a419d3e81b7c-metadata.json
```

## 6. Bundle и тесты проверенного снимка

Выполняются в локальном checkout снимка `1183cfc` с его окружением (исходный код продукта в этот репозиторий не входит):

```powershell
# Из корня локального снимка
$env:ACADEMIC_DATA_ENV = 'test'
$env:ACADEMIC_DATA_DATABASE_URL = ''
& .\.venv\Scripts\academic-data.exe bundle validate --input .\data\bmstu-2026 --output .\bundle-validate-current.json
& .\.venv\Scripts\academic-data.exe bundle import --input .\data\bmstu-2026 --dry-run --output .\bundle-dryrun-current.json

$env:ACADEMIC_DATA_DATABASE_URL = ''
$env:PYTHONUTF8 = '1'
& .\.venv\Scripts\python.exe -m pytest -q   # 181 passed, 29 skipped, 1 warning

Push-Location .\apps\web-react-poc; npm test; Pop-Location   # 180 passed (22 files)
Push-Location .\apps\web; npm test; Pop-Location             # 23 passed
```

Ожидаемые результаты снимка сохранены в `evidence/bundle-*`, `evidence/pytest-baseline.log`, `evidence/vitest-baseline.log`, `evidence/web-test-baseline.log`.

## 7. Проверка исследования stage-07

```bash
cd stage-07
python code/verify_results.py
```

Ожидается `EXIT=0` и статусы `19/7/22` по гипотезам и `55/29/2/1` по сценариям (`evidence/research-stage07-verify.log`).

## 8. Ограничения воспроизведения

- Исходный код продукта и локальные БД/дампы в публичный репозиторий не входят; полное воспроизведение проверок схемы/тестов требует локального checkout проверенного снимка `1183cfc` и локальной read-only копии схемы.
- Публичная Андромеда `v1.0.1` новее проверенного снимка; для неё требуется отдельная дельта-проверка.
- PG16 integration, Directus runtime, Playwright e2e и production-проверки не выполнялись.
- Часть исходных материалов исключена из публичной поставки (`EXCLUDED_MATERIALS.md`).
