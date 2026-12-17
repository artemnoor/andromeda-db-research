# REPRODUCE — Stage 05.1.1 remediation

Все пути ниже — относительные/плейсхолдеры; локальные абсолютные пути, пароли и секреты не
публикуются. Используется только одноразовый локальный PostgreSQL 16.12 (loopback); production
не опрашивается.

## 1. Получить версии

```text
Product:  https://github.com/artemnoor/andromeda.git
          branch db-v2/physical-implementation
          commit 91ea1b6bb0a4df5ab4060fc0755f631302c85037
Research: https://github.com/artemnoor/andromeda-db-research.git
          branch db-v2/stage-05-physical-implementation
          remediation package: db-v2/stage-05/05-01-academic-core/remediation/
Audit:    commit 8b179039ef55f6ce20a91ba5f6bb8393d03c1093 (immutable evidence/tests)
Source:   commit 70d780f3d0c59f3ca2b6b8428136d039af93cfd7 (pinned BMSTU public slice)
```

```powershell
git clone --branch db-v2/physical-implementation --single-branch https://github.com/artemnoor/andromeda.git <product-clone>
git -C <product-clone> rev-parse HEAD   # 91ea1b6bb0a4df5ab4060fc0755f631302c85037
git clone --branch db-v2/stage-05-physical-implementation --single-branch https://github.com/artemnoor/andromeda-db-research.git <research-clone>
```

Требуется Python 3.11.x, PostgreSQL 16.12 binaries (`postgres --version` / `initdb`/`pg_ctl` в
`<pg16-bin>`), пакеты из `backend/db_v2/pyproject.toml` (SQLAlchemy 2.0.36, Alembic 1.14.0,
psycopg 3.3.4, pytest 8.3.4).

## 2. Переменные окружения (пример)

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = '<product-clone>/backend/db_v2'
$env:ANDROMEDA_DB2_PG_BIN = '<pg16-bin>'
$env:ANDROMEDA_DB2_TMP = '<scratch-dir>'
# optional benchmark output:
$env:ANDROMEDA_DB2_BENCHMARK_OUTPUT = '<scratch-dir>/benchmark-f14.json'
```

## 3. Полный product suite (43 теста)

```powershell
python -m pytest <product-clone>/backend/db_v2/tests -q
```

Ожидание на PostgreSQL 16.12: **43 passed / 0 failed / 0 skipped** (ориентир ~6 минут;
3 non-failing warnings). Тесты сами создают одноразовый кластер (`server_version_num=160012`),
применяют `0001_foundation…0006_remediation` и используют только synthetic fixtures и pinned
публичный bundle.

Отдельные проверки:

```powershell
python -m pytest <product-clone>/backend/db_v2/tests/test_remediation_migration_upgrade.py -q
python -m pytest <product-clone>/backend/db_v2/tests/test_remediation_import_repro.py -q
python -m pytest <product-clone>/backend/db_v2/tests/test_remediation_performance.py -q
```

- `test_remediation_migration_upgrade.py`: создаёт БД на `0005_publication`, заполняет её,
  выполняет Alembic upgrade head (`0006_remediation`), проверяет backfill-report, re-enabled
  immutability triggers и `legacy_undeclared`.
- `test_remediation_import_repro.py`: проверяет LF/CRLF/tamper pinned-файлов и два независимых
  свежих импорта (равный `manifest_digest`, receipts 1459/1459/1459).
- `test_remediation_performance.py`: 1479 → 3479 → 10479 entries; пишет JSON метрик при
  заданном `ANDROMEDA_DB2_BENCHMARK_OUTPUT`.

## 4. Проверка отдельных артефактов

```powershell
# зафиксированные SHA/версии и отчёты
Get-Content <research-clone>/db-v2/stage-05/05-01-academic-core/remediation/evidence/product-commit.json
Get-Content <research-clone>/db-v2/stage-05/05-01-academic-core/remediation/evidence/fresh-clone-verification.json
# benchmark и import/migration evidence
Get-Content <research-clone>/db-v2/stage-05/05-01-academic-core/remediation/raw-results/benchmark-f14.json
Get-Content <research-clone>/db-v2/stage-05/05-01-academic-core/remediation/raw-results/import-migration-evidence.json
```

SVG/CSV валидация матрицы находок: `remediation-matrix.csv` содержит 26 строк данных
(F-01…F-19, REFUTED-01/02, KL-01…03, BLOCKED-01/02); структурные карты —
`evidence/test-coverage-map.json`.

## 5. Исторический audit suite (ожидаемые падения)

```powershell
# audit tests находятся в audit commit 8b179039... (reproduction-tests/)
$env:ANDROMEDA_PRODUCT_ROOT = '<product-clone>'
python -m pytest <audit-clone>/db-v2/stage-05/05-01-academic-core/independent-audit/reproduction-tests -q
```

Ожидание на remediated product: **1 passed / 16 failed**. Это исторические тесты,
фиксирующие дефекты до 0006 (или не содержащие новых обязательных receipts/грантов); таблица
причин — `raw-results/audit17-on-remediation.md`. Исторические файлы аудита не изменяются;
независимая re-audition должна использовать обновлённые тесты/ожидания.

## 6. Fresh-clone проверка

```powershell
git clone --branch db-v2/physical-implementation --single-branch https://github.com/artemnoor/andromeda.git <fresh-clone>
git -C <fresh-clone> rev-parse HEAD          # 91ea1b6bb0a4df5ab4060fc0755f631302c85037
git -C <fresh-clone> status --short          # пусто
python -m pytest <fresh-clone>/backend/db_v2/tests -q
```

Результат финального прогона: `43 passed` за 377.85 s (`raw-results/final-product43.txt`).
Повторный запуск создаёт новый одноразовый кластер; локальные пути и пароли не логируются в
публикуемых артефактах.

## 7. Границы

- Не запускать против production или существующей БД 1.0; миграции требуют
  `db2_meta.environment` test/ci и точного имени БД `andromeda_db2_(test|ci)_...`.
- Не публиковать `.env`, пароли, токены, приватные дампы и локальные пути.
- Не выполнять merge в `main` и не начинать Stage 05.2 до независимой re-audition.
