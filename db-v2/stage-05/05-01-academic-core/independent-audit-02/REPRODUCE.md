# Воспроизведение

Только локальная лаборатория, без подключений к существующим БД. Нужны полная история Git, Python 3.11.9, PowerShell 7, PostgreSQL 16.12 с клиентскими утилитами и btree_gist. Подготовить чистый короткий путь без пробелов. В нём должны быть отдельные клоны product и research. В research выбрать ветку db-v2/stage-05-01-02-independent-audit, у которой базовый коммит 3ea7b7a. В product использовать отдельный чистый клон artemnoor/andromeda. Пакеты и параметры окружения приведены также в [инструкции разработчика](../remediation-02/REPRODUCE.md). Никаких пользовательских выгрузок не требуется.

```powershell
$w = (Get-Location).Path
if ($env:AUDIT_ADMIN_DSN -or $env:AUDIT_TEMPLATE_DB) { throw 'Disposable clusters only' }
$env:DATABASE_URL = $null
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:ANDROMEDA_DB2_PG_BIN = '<PG-16.12-bin>'
& "$env:ANDROMEDA_DB2_PG_BIN/postgres.exe" --version
$env:ANDROMEDA_DB2_TMP = $env:TEMP = $env:TMP = (New-Item -ItemType Directory "$w/tmp").FullName
$s = "$w/research/db-v2/stage-05/05-01-academic-core"
$a = "$s/independent-audit-02"
$m = "$s/remediation-02"
$old = "$s/re-audit"
git -C product checkout --detach ebcd50f4ff25bb145d6c88aa6d04bd8ce4b4cfc5
git clone --local product base
git -C base checkout --detach 91ea1b6bb0a4df5ab4060fc0755f631302c85037
git clone --local base red
Copy-Item product/backend/db_v2/tests/test_0512_evidence.py,product/backend/db_v2/tests/test_0512_isolation.py red/backend/db_v2/tests/
python -m venv .venv
$py = "$w/.venv/Scripts/python.exe"
& $py -m pip install pytest==8.3.4 sqlalchemy==2.0.36 alembic==1.14.0 'psycopg[binary]==3.3.4'
function Select-AuditCheckout([string]$name) {
    $env:ANDROMEDA_PRODUCT_ROOT = "$w/$name"
    $env:PYTHONPATH = "$w/$name/backend/db_v2;$old/reproduction-tests"
    Set-Location "$w/$name/backend/db_v2"
}
Select-AuditCheckout base
& $py -m pytest -vv tests *> "$w/base.log"
& $py -m pytest -vv "$old/reproduction-tests" *> "$w/original.log"
Select-AuditCheckout red
& $py -m pytest -vv "$m/regression-tests/test_coverage.py" *> "$w/red1.log"
& $py -m pytest -vv tests/test_0512_isolation.py tests/test_0512_evidence.py -k 'not dependency_inventory' *> "$w/red2.log"
Select-AuditCheckout product
& $py -m pytest -vv tests *> "$w/product.log"
& $py "$m/scripts/positive_audit.py" *> "$w/positive.log"
$m1 = 'tests/test_m1_foundation.py::test_migration_repeat_and_guard'
$legacy = 'tests/test_0512_legacy.py::test_nf05_already_backfilled_claim_review'
& $py -m pytest -vv $legacy $m1 *> "$w/pair.log"
& $py -m pytest -vv $m1 $legacy *> "$w/reverse.log"
$files = Get-ChildItem tests/test_*.py | Where-Object Name -ne 'test_m1_foundation.py' | Sort-Object Name | ForEach-Object { $_.FullName }
& $py -m pytest -vv tests/test_m1_foundation.py @files *> "$w/reordered.log"
$env:PYTHONPATH = "$w/product/backend/db_v2/tests;$env:PYTHONPATH"
& $py -m pytest -vv "$a/writer_zone.py" *> "$w/zone.log"
foreach ($name in 'base','product') {
    Select-AuditCheckout $name
    & $py "$old/scripts/benchmark_reaudit.py" > "$w/$name-bench.json"
    & $py "$a/profile_queries.py" > "$w/$name-probe.json"
    & $py "$a/cost.py" > "$w/$name-cost.json"
}
Select-AuditCheckout product
& $py "$m/scripts/inventory.py" > "$w/inventory.json"
& $py "$m/scripts/scope_sweep.py" > "$w/scope_sweep.json"
& $py "$old/scripts/provenance_audit.py" > "$w/provenance_audit.json"
& $py "$a/scale.py" > "$w/scale.jsonl"
& $py "$a/bounded.py" > "$w/bounded.jsonl"
& $py "$a/boundaries.py" > "$w/overlay.json"
& $py "$a/campus.py" > "$w/campus.json"
& $py "$a/check.py"
```

Ожидаемые ненулевые коды pytest — red1, red2, product и pair. Проверять причины и количество по [протоколу](results/tests.json), исключить ошибки подготовки окружения. В базовом и обоих больших продуктовых наборах, а также приёмочных проверках с ORM были предупреждения интроспекции. Для запуска с пустой историей 0005 не хватит Git-объектов. Рабочие каталоги для каждой БД создаются автоматически. Время, ID и размеры кластеров могут меняться.

`check.py` проверяет опубликованные данные. Для сверки повторного эксперимента скопировать `collect.py` в корень лаборатории и запустить `& $py "$w/collect.py" $w`. Сравнить новую папку results с опубликованной. Скрипт фильтрует протоколы и проверяет числа по сводкам pytest. Полные исходные логи, дампы и произвольный вывод CLI не публиковать.
