# Stage 05.1 — независимое воспроизведение (independent audit)

> Все проверки выполняются только на одноразовом локальном PostgreSQL 16.12
> (`server_version_num = 160012`). Production не используется; секреты/рабочие дампы не нужны.
> Пароли в примерах ниже — локальные тестовые; замените на свои.

## 1. Требования и чистые клоны

- PostgreSQL 16.12 binaries (`initdb`, `pg_ctl`, `psql`, `pg_dump`, `pg_restore`);
- Python 3.11.9 с зависимостями продукта: SQLAlchemy 2.0.36, Alembic 1.14.0,
  psycopg 3.3.4, pytest 8.3.4;
- Product: `https://github.com/artemnoor/andromeda`, commit
  `8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a` (ветка `db-v2/physical-implementation`);
- Research: `https://github.com/artemnoor/andromeda-db-research`, ветка
  `db-v2/stage-05-01-independent-audit` (база `57061821a54746625c260dff1893359045d4bb8e`).

```powershell
$audit = "C:\path\to\audit-work"; New-Item -ItemType Directory -Force $audit | Out-Null
git clone --no-checkout https://github.com/artemnoor/andromeda.git "$audit\product"
git -C "$audit\product" checkout --detach 8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a
git clone --branch db-v2/stage-05-01-independent-audit https://github.com/artemnoor/andromeda-db-research.git "$audit\research"
$env:ANDROMEDA_PRODUCT_ROOT = "$audit\product"
$env:ANDROMEDA_DB2_PG_BIN = "C:\ProgramData\opencode-pg16\pgsql\bin"   # PostgreSQL 16.12 bin
$env:PYTHONUTF8 = "1"
$py = "C:\Users\Артём\AppData\Local\Programs\Python\Python311\python.exe"
```

> Примечание: для импорта МГТУ на Windows с `core.autocrlf=true` pinned-файлы
> `taxonomy.py`/`discipline.py` имеют CRLF-хэши, совпадающие с константами адаптера; на чистом LF
> checkout (`core.autocrlf=false`) они не совпадают — это подтверждённый дефект F-10, а не ошибка
> стенда. Тест `test_m3_import_audit.py` воспроизводит оба факта.

## 2. Существующие 25 тестов продукта (независимый прогон)

```powershell
$env:PYTHONPATH = "$audit\product\backend\db_v2"
$env:ANDROMEDA_DB2_TMP = "$audit\tmp-pytest"
New-Item -ItemType Directory -Force $env:ANDROMEDA_DB2_TMP | Out-Null
& $py -m pytest "$audit\product\backend\db_v2\tests" -v `
  *> "$audit\research\db-v2\stage-05\05-01-academic-core\independent-audit\raw-results\m0\existing-25-pytest.txt"
```

Ожидается: **25 passed, 0 failed, 0 skipped** (в независимом прогоне 135.44 s на PG16.12).
Тест каждый раз создаёт собственный одноразовый кластер в `ANDROMEDA_DB2_TMP` и удаляет его.
Ограничение: `test_m5_import.py::test_tampered_pinned_source_is_rejected` использует
`D:\andromeda-product-stage05` (F-19); на чистом хосте без этого каталога тест упадёт.

## 3. Независимые 17 тестов аудита (одноразовый кластер)

По умолчанию `auditlib.AuditEnv` сам создаёт одноразовый кластер PostgreSQL 16.12, применяет
5 миграций продукта через Alembic и удаляет кластер после сессии. Переменные
`AUDIT_ADMIN_DSN`/`AUDIT_TEMPLATE_DB` не требуются.

```powershell
Remove-Item Env:AUDIT_ADMIN_DSN -ErrorAction SilentlyContinue
Remove-Item Env:AUDIT_TEMPLATE_DB -ErrorAction SilentlyContinue
$env:PYTHONPATH = "$audit\product\backend\db_v2"
$audit_tests = "$audit\research\db-v2\stage-05\05-01-academic-core\independent-audit\reproduction-tests"
& $py -m pytest $audit_tests -v `
  *> "$audit\research\db-v2\stage-05\05-01-academic-core\independent-audit\raw-results\m4\independent-audit-tests.txt"
```

Ожидается: **17 passed, 0 failed, 0 skipped** (в независимом прогоне 71.79 s).
Тесты намеренно воспроизводят подтверждённые дефекты и **проходят**, когда дефект
воспроизведён; после исправления реализации их утверждения должны быть инвертированы
разработчиком (см. `remediation-plan.md`).

Состав файлов:

| Файл | Что проверяет |
| --- | --- |
| `test_m3_deploy_recovery.py` | guard deploy (production/non-loopback/имя БД), pg_dump/pg_restore |
| `test_m3_import_audit.py` | pinned source SHA/git blob/LF-клон, 410→389, 21 quarantine, 390 external ID, control rows, round-trip 1096/0, replay/conflict, отсутствие claims/receipts |
| `test_p0_publication.py` | P0.1 foreign components/leak, P0.2 required orgs/read_joint, P0.3 completeness/version consistency, joint_agreement reference mismatch |
| `test_p0_security.py` | cross-org writes/identity/joint, grant escalation/revocation, receipt contradictory/failed/reject/foreign scope |
| `test_p1_concurrency.py` | activation timestamp inversion, validate idempotency stale result, activation after revoke, positive concurrent activation/rollback-retry |
| `test_p1_identity_temporal.py` | unmerge redirect clock vs effective_at, positive temporal/identity/overlap/unknown/reciprocal merge |
| `test_p1_reproducibility.py` | два чистых импорта дают разные manifest_digest |

### Опционально: быстрый режим с уже поднятым аудит-кластером

Можно поднять собственный PostgreSQL 16.12 и создать шаблон `andromeda_db2_test_auditbase`
(5 миграций через `deploy_isolated.py` или `bootstrap_database`+Alembic), затем:

```powershell
$env:AUDIT_ADMIN_DSN = "postgresql://postgres:<local-pw>@127.0.0.1:<port>/postgres"
$env:AUDIT_TEMPLATE_DB = "andromeda_db2_test_auditbase"
```

`auditlib` создаст логины `andromeda_test_*` и клонирует шаблон под каждый тест.

## 4. Физическая инвентаризация, ORM parity, pinned source, производительность

```powershell
# 1) Инвентаризация схемы/грантов/RLS/constraints (результат в JSON)
& $py "$audit\research\db-v2\stage-05\05-01-academic-core\independent-audit\reproduction-tests\verify_orm_constraints.py" `
  --output "$audit\research\db-v2\stage-05\05-01-academic-core\independent-audit\raw-results\m3\orm-vs-db-constraints.json"

# 2) Производительность: import/manifest/validate/activate/read/verify/DB/WAL + scaling + EXPLAIN
& $py "$audit\research\db-v2\stage-05\05-01-academic-core\independent-audit\reproduction-tests\benchmark_performance.py" `
  --output "$audit\research\db-v2\stage-05\05-01-academic-core\independent-audit\raw-results\m3\performance.json"
```

Ожидаемые контрольные значения (независимый стенд, 1479 entries):
`import≈2.7–3.1s`, `manifest≈1.7–1.9s`, `validate≈1.05–1.2s`, `activate≈0.96–1.1s`,
`read≈0.6–0.7s`, `verify≈0.96–1.1s`, `roundtrip checked=1096/errors=0`,
scaling `1679→~1.4s … 3079→~3.0–3.4s` (значения зависят от стенда/checkpoint).

Для физической инвентаризации использовался отдельный скрипт (в текущей ветке сохранён
`raw-results/m0/physical-claims-verification.json`): запросы к `pg_class/pg_proc/pg_constraint/
pg_policy/pg_roles/has_*_privilege`, а также сравнение таблиц/колонок SQLAlchemy с БД.
Ключевые ожидаемые значения: 79 таблиц + 1 view, 8 схем, 153 функции, 93 SECURITY DEFINER,
0 `PUBLIC EXECUTE`, 79/79 RLS, 0 табличных/колоночных/sequence-прав, owner `andromeda_db2_owner`.

## 5. Где лежат сырые результаты

- `raw-results/m0/existing-25-pytest.txt` — независимый прогон 25 тестов;
- `raw-results/m0/physical-claims-verification.json` — фактическая схема/гранты/RLS;
- `raw-results/m3/pinned-source-verification.json` — сравнение pinned SHA с git blob;
- `raw-results/m3/orm-vs-db-constraints.json` — расхождения ORM/БД;
- `raw-results/m3/performance.json` — измерения и scaling;
- `raw-results/m4/independent-audit-tests.txt` — независимый набор 17 тестов;
- `raw-results/m1/`, `raw-results/m2/`, `raw-results/m3/` — дополнительные срезы тестов по блокам.

## 6. Ограничения воспроизведения

- Нужны именно PostgreSQL 16.12 binaries (guard проверяет `server_version_num=160012`).
- Тесты создают временные БД/кластеры и не требуют production или приватных дампов.
- `test_tampered_pinned_source_is_rejected` продукта требует исправления F-19 для чистого хоста.
- На Linux/LF-клоне реальный импорт МГТУ падает из-за F-10, пока pinned-хэши не приведены к
  версионированным байтам; это ожидаемое воспроизведение дефекта, а не ошибка аудита.
- Повторная проверка production parity/PITR/RPO/RTO/T45/taxonomy-22 вне границ этого
  изолированного аудита (BLOCKED/KNOWN_LIMITATION).
