# Stage 05.1 — воспроизведение

> Все команды выполняются только на локальном/одноразовом PostgreSQL 16.12. Production не
> опрашивается. Пароли и DSN с секретами не коммитятся; используйте локальные значения в переменных
> окружения. Примеры приведены для Windows PowerShell и Python 3.11.

## 1. Требования

- PostgreSQL 16.12 binaries (`server_version_num = 160012`), `pg_dump`/`pg_restore`/`initdb`/`pg_ctl`.
- Python 3.11.9 с зависимостями `psycopg[binary]` 3.3.4, SQLAlchemy 2.0.36, Alembic 1.14.0,
  pytest 8.3.4.
- Product-репозиторий `artemnoor/andromeda`, ветка `db-v2/physical-implementation` (коммит с M6,
  потомок `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`).
- Research-репозиторий `artemnoor/andromeda-db-research`, ветка
  `db-v2/stage-05-physical-implementation` (от `49935b7e229d0e0b28e0c9fad668b2a23b7f28e2`).

## 2. Полный прогон тестов (25 тестов)

```powershell
$env:PYTHONPATH = "D:\andromeda-product-stage05\backend\db_v2"
$env:PYTHONUTF8 = "1"
$env:ANDROMEDA_DB2_PG_BIN = "D:\andromeda-stage04-lab\pgsql\bin"   # PostgreSQL 16.12 bin
$env:ANDROMEDA_DB2_TMP = "D:\andromeda-stage05-tmp"                # ASCII scratch dir
& "C:\Users\Артём\AppData\Local\Programs\Python\Python311\python.exe" -m pytest `
  "D:\andromeda-product-stage05\backend\db_v2\tests" -v
```

Ожидается: `25 passed`, 0 failed/skipped. Тестовая сессия сама создаёт одноразовый кластер PostgreSQL
16.12 в `ANDROMEDA_DB2_TMP`, накатывает все 5 миграций, импортирует реальный академический срез МГТУ
из pinned bundle и удаляет кластер после завершения. Для фиксации вывода:

```powershell
... -m pytest "D:\andromeda-product-stage05\backend\db_v2\tests" -v *> raw-results\m6\pytest.txt
```

## 3. Развёртывание в изолированную БД и проверка guard

```powershell
$env:ANDROMEDA_DB2_ADMIN_DSN = "postgresql://postgres:<local-password>@127.0.0.1:55432/postgres"
$env:PYTHONUTF8 = "1"
$py = "C:\Users\Артём\AppData\Local\Programs\Python\Python311\python.exe"
$script = "D:\andromeda-product-stage05\backend\db_v2\scripts\deploy_isolated.py"

# первичное развёртывание (создаёт роли/БД с маркером, применяет Alembic head)
& $py $script --database andromeda_db2_test_local --environment test

# повторный запуск — no-op, exit 0
& $py $script --database andromeda_db2_test_local --environment test

# guard: должен завершиться exit 1
& $py $script --database andromeda_db2_test_local --environment production
$env:ANDROMEDA_DB2_ADMIN_DSN = "postgresql://postgres:secret@203.0.113.5:5432/postgres"
& $py $script --database andromeda_db2_test_local --environment test
$env:ANDROMEDA_DB2_ADMIN_DSN = "postgresql://postgres:<local-password>@127.0.0.1:55432/postgres"
& $py $script --database production_main --environment test
```

Скрипт отказывает при не-loopback host, environment не из `{test, ci}`, имени БД вне
`andromeda_db2_(test|ci)_...`, неверном маркере/версии PostgreSQL/роли. Ручной запуск Alembic:

```powershell
$env:ANDROMEDA_DB2_ENVIRONMENT = "test"
$env:ANDROMEDA_DB2_EXPECTED_DATABASE = "andromeda_db2_test_local"
$env:ANDROMEDA_DB2_URL = "postgresql+psycopg://andromeda_db2_migrator:<migrator-pw>@127.0.0.1:55432/andromeda_db2_test_local"
cd D:\andromeda-product-stage05\backend\db_v2
& $py -m alembic -c alembic.ini upgrade head
```

## 4. Что и где искать в свидетельствах

| Артефакт | Назначение |
| --- | --- |
| `raw-results/m6/pytest.txt` | полный verbose-вывод 25 тестов |
| `raw-results/m6/deploy.txt` | deploy, repeat, guard-отказы |
| `raw-results/m6/import-release-evidence.json` | counts импорта, round-trip, digest/entries выпуска v1 |
| `raw-results/m1..m5/pytest.txt` | результаты предыдущих блоков |
| `evidence/physical-inventory-summary.json` | инвентаризация 79 таблиц/153 функций/RLS/прав |
| `evidence/m0-input-control.md` | входной контроль Stage 02/03/04 |
| `physical-model.md`, `physical-erd.mmd` | физическая модель и ERD |
| `migration-inventory.csv`, `physical-mapping.csv`, `invariant-verification.csv`, `access-matrix.csv` | матрицы трассировки |
| `import-report.md`, `release-verification.md`, `test-results.md` | отчёты M5/M6 |
| `defects-and-fixes.csv`, `remaining-limitations.md`, `GO-NO-GO.md` | дефекты, ограничения, решение |

## 5. Проверка свежего клона

```powershell
git clone --branch db-v2/physical-implementation <product-remote> D:\andromeda-fresh-product
git clone --branch db-v2/stage-05-physical-implementation <research-remote> D:\andromeda-fresh-research
git -C D:\andromeda-fresh-product rev-parse HEAD
git -C D:\andromeda-fresh-research rev-parse HEAD
# повторить раздел 2 с PYTHONPATH=D:\andromeda-fresh-product\backend\db_v2
```

Ожидается: клоны содержат те же SHA, что и рабочие ветки; полный pytest на свежем клоне — 25 passed.
Product-клон требует наличия pinned bundle `backend/data/bmstu-2026` (он входит в product-репозиторий
на commit `70d780f`); адаптер сверяет SHA-256 7 файлов.

## 6. Ограничения воспроизведения

- Нужны PostgreSQL 16.12 binaries и локальный disposable-кластер; другой minor-версии guard не пропустит.
- Тесты создают временные кластеры/БД и не требуют production-доступа или приватных дампов.
- Для повторного получения `import-release-evidence.json` можно временно выполнить тест-сценарий
  публикации первого выпуска (см. `tests/test_m5_release.py` и `adapters/bmstu.py`) либо использовать
  сохранённый файл как эталон.
