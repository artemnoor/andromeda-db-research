# REPRODUCE — Stage 05.1.1 independent re-audit

Все пути — относительные/плейсхолдеры; локальные абсолютные пути, пароли и секреты не публикуются. Используется только одноразовый локальный PostgreSQL 16.12 (loopback); production не опрашивается.

## 1. Версии

```text
Product:  https://github.com/artemnoor/andromeda.git
          branch db-v2/physical-implementation
          commit 91ea1b6bb0a4df5ab4060fc0755f631302c85037
Research: https://github.com/artemnoor/andromeda-db-research.git
          base commit 69530c7ea92b43dd23d1712ee0dcd809e3e03231
          branch db-v2/stage-05-01-re-audit
Initial audit: 8b179039ef55f6ce20a91ba5f6bb8393d03c1093 (immutable)
Pinned BMSTU source: 70d780f3d0c59f3ca2b6b8428136d039af93cfd7
```

```powershell
git clone --branch db-v2/physical-implementation --single-branch https://github.com/artemnoor/andromeda.git <product-clone>
git -C <product-clone> rev-parse HEAD          # 91ea1b6bb0a4df5ab4060fc0755f631302c85037
git clone --branch db-v2/stage-05-01-re-audit --single-branch https://github.com/artemnoor/andromeda-db-research.git <research-clone>
```

Требуется Python 3.11.x с зависимостями `backend/db_v2/pyproject.toml` (SQLAlchemy 2.0.36, Alembic 1.14.0, psycopg 3.3.4, pytest 8.3.4) и PostgreSQL 16.12 binaries.

## 2. Переменные окружения (пример)

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = '<product-clone>/backend/db_v2;<research-clone>/db-v2/stage-05/05-01-academic-core/re-audit/reproduction-tests'
$env:ANDROMEDA_PRODUCT_ROOT = '<product-clone>'
$env:ANDROMEDA_DB2_PG_BIN = '<pg16-bin>'
$env:ANDROMEDA_DB2_TMP = '<scratch-dir>'
$env:TEMP = '<scratch-dir>'
$env:TMP = '<scratch-dir>'
```

Тесты создают собственный одноразовый кластер PostgreSQL 16.12 (`server_version_num=160012`) и проверяют версию; production/секреты не используются.

## 3. Полный продуктовый набор (43 теста)

```powershell
python -m pytest <product-clone>/backend/db_v2/tests -q
```

Ожидание на PostgreSQL 16.12: **43 passed / 0 failed / 0 skipped** (~6–7 минут; 3 non-failing library warnings). Независимый результат re-audit: `43 passed, 3 warnings in 408.98s` (`raw-results/product43-pytest.txt`).

## 4. Независимый набор повторной приёмки (19 тестов)

```powershell
python -m pytest <research-clone>/db-v2/stage-05/05-01-academic-core/re-audit/reproduction-tests -q
```

Покрывает F-01…F-19, новые подтверждённые дефекты NF-01…NF-08 (характеризация), полный upgrade 0005→0006, ORM-контракт, реальный импорт и provenance. Ожидание: **19 passed / 0 failed / 0 skipped** (`raw-results/re-audit-pytest.txt`). Отдельные файлы:

```powershell
python -m pytest <...>/reproduction-tests/test_reaudit_publication.py -q
python -m pytest <...>/reproduction-tests/test_reaudit_security.py -q
python -m pytest <...>/reproduction-tests/test_reaudit_concurrency.py -q
python -m pytest <...>/reproduction-tests/test_reaudit_import_orm.py -q
python -m pytest <...>/reproduction-tests/test_reaudit_migration_upgrade.py -q
```

`test_reaudit_migration_upgrade.py` сам извлекает baseline adapter commit `8d1da8f…` из git-истории `<product-clone>` через `git show` и формирует минимальный baseline-root с CRLF для двух taxonomy `.py`; никакие локальные пути не требуются.

## 5. Входной контроль, schema inventory, guard

```powershell
python <research-clone>/db-v2/stage-05/05-01-academic-core/re-audit/scripts/input_control.py > raw-results/input-control.json
```

Проверяет точные SHA, diff/границы, неизменность blob `0001…0005`, clean deploy 6 миграций, повторный no-op, schema fingerprint clean/template, guard-отказы и фактический инвентарь схемы/привилегий. Ожидание: `clean_migrate_rc=0`, `repeat_migrate_rc=0`, `alembic_version=0006_remediation`, все guard `rejected=true`, `schema_fingerprint_equal_clean_vs_template=true`.

## 6. Provenance-аудит реального импорта

```powershell
python <research-clone>/.../re-audit/scripts/provenance_audit.py > raw-results/provenance-audit.json
```

Ожидание: 410→389/21 quarantine/412 observations/390 external IDs/1479 entries; 1459/1459/1459 claims/evidence/accepted facts; `all_receipts_assert_receipt_checked=1459`, `complete_chain_count=1459`, round-trip `1096/0`, `bundle_digest=2f69c714…`, `manifest_digest=64649932…`; 9 sample traces с `raw_value_matches_source_line=true` и `value_digest_valid=true`; перечень компонентов без квитанций.

## 7. Компактный benchmark (1479/3479/10479 entries)

```powershell
python <research-clone>/.../re-audit/scripts/benchmark_reaudit.py > raw-results/benchmark-reaudit.json
```

Ожидание: все три валидации `passed`, `coverage_kind=full`, entry_count 1479/3479/10479; измерены manifest build, validate, activate, read, read_active, verify, digest. Полная S15/S16 не запускается.

## 8. Исторические артефакты

Старые тесты исходного аудита (`8b179039…`) не изменялись. Их запуск на remediated product не заменяет новый набор: часть тестов фиксировала дефектное поведение до 0006 и ожидаемо падает; положительные сценарии покрыты новыми тестами. Фактический контрольный прогон: `16 failed / 1 passed` (`raw-results/historical-audit17-summary.txt`). Исходный `findings.csv`, `acceptance-matrix.csv` и `reproduction-tests/` доступны в коммите `8b179039…`.

## 9. Границы

- Не запускать против production или рабочей БД 1.0; миграции требуют `test/ci` environment, loopback и точного имени `andromeda_db2_(test|ci)_...`.
- Не публиковать `.env`, пароли, токены, приватные дампы и локальные пути; `raw-results/` в этом каталоге санитизированы.
- Не изменять product-ветку и `main`; не начинать Stage 05.2 до отдельного решения.
