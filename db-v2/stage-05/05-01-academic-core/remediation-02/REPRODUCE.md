# Повтор в чистых клонах

Понадобятся Git с полной историей обоих проектов, Python 3.11 (проверено на 3.11.9), PowerShell 7, PostgreSQL 16.12 с initdb, pg_ctl, pg_dump и pg_restore. Использовать отдельную лабораторную учётную запись, пустой каталог с коротким ASCII-путём, локальные случайные порты и штатные временные кластеры тестов. Подключение к существующей БД не требуется. Ниже заменить путь к bin. Установку выполнять в новом окружении.

```powershell
if ($env:AUDIT_ADMIN_DSN -or $env:AUDIT_TEMPLATE_DB) { throw 'Use an isolated shell' }
$lab = (Get-Location).Path
$env:ANDROMEDA_DB2_PG_BIN = '<PostgreSQL-16.12-bin>'
& "$env:ANDROMEDA_DB2_PG_BIN/postgres.exe" --version
$env:PYTHONUTF8 = '1'
$env:ANDROMEDA_DB2_TMP = (New-Item -ItemType Directory -Path "$lab/tmp").FullName
$env:TEMP = $env:TMP = $env:ANDROMEDA_DB2_TMP
$branch = 'codex/stage-05-1-2'
git clone --branch $branch https://github.com/artemnoor/andromeda.git product
git clone --branch $branch https://github.com/artemnoor/andromeda-db-research.git research
git -C product checkout --detach ebcd50f4ff25bb145d6c88aa6d04bd8ce4b4cfc5
git -C research rev-parse HEAD
git clone --local product baseline
git -C baseline checkout --detach 91ea1b6bb0a4df5ab4060fc0755f631302c85037
python -m venv .venv
$python = "$lab/.venv/Scripts/python.exe"
& $python -m pip install pytest==8.3.4 sqlalchemy==2.0.36 alembic==1.14.0 'psycopg[binary]==3.3.4'
$stage = "$lab/research/db-v2/stage-05/05-01-academic-core"
$audit = "$stage/re-audit"
$work = "$stage/remediation-02"
function Select-LabProduct([string]$name) {
    $env:ANDROMEDA_PRODUCT_ROOT = "$lab/$name"
    $env:PYTHONPATH = "$lab/$name/backend/db_v2;$audit/reproduction-tests"
    Set-Location "$lab/$name/backend/db_v2"
}
Select-LabProduct baseline
& $python -m pytest -vv tests
& $python -m pytest -vv "$audit/reproduction-tests"
& $python "$audit/scripts/benchmark_reaudit.py"
& $python "$work/scripts/probe.py"
Select-LabProduct product
& $python -m pytest -vv tests
& $python "$work/scripts/positive_audit.py"
& $python "$work/scripts/inventory.py"
& $python "$work/scripts/scope_sweep.py"
& $python "$audit/scripts/provenance_audit.py" > "$lab/private-provenance.json"
& $python "$audit/scripts/benchmark_reaudit.py"
& $python "$work/scripts/probe.py"
& $python "$work/scripts/check_package.py"
```

Сверить research SHA с опубликованным коммитом этого пакета. Для версии, отличающейся от опубликованной, сначала выполнить `git -C research checkout --detach <research-sha>` из каталога лаборатории. Каждый положительный запуск должен вернуть 0. Продукт можно разбить на четыре группы по протоколу [product.txt](raw-results/product.txt). В исходной ветке ожидаются 43 + 19, в итоговой 67 + 21. `positive_audit.py` применяет [patch](regression-tests/acceptance.patch) только в новом временном каталоге. Реализация 0005 загружается тестом из Git 8d1da8f. Восстановление исходных CRLF в этой фикстуре нужно для старого алгоритма проверки. Проверки основного адаптера работают со штатными защитами.

## Дополнительное воспроизведение отказов на 91ea1b6

Запускать после штатной проверки исходного клона. В отдельную копию переносятся только тесты. Нужны четыре сбоя покрытия, десять изоляции и четыре свидетельств вместе с карантином. Неудачный выход pytest здесь ожидается. Ошибки импорта или запуска PostgreSQL не засчитывать. Для NF-04/05 смотреть обратные assertions `test_reaudit_migration_upgrade.py` и положительный `tests/test_0512_legacy.py`.

```powershell
git clone --local "$lab/baseline" "$lab/red"
Copy-Item "$lab/product/backend/db_v2/tests/test_0512_isolation.py" "$lab/red/backend/db_v2/tests/"
Copy-Item "$lab/product/backend/db_v2/tests/test_0512_evidence.py" "$lab/red/backend/db_v2/tests/"
Select-LabProduct red
& $python -m pytest -vv "$work/regression-tests/test_coverage.py"
& $python -m pytest -vv tests/test_0512_isolation.py -k 'not dependency_inventory'
& $python -m pytest -vv tests/test_0512_evidence.py
```

Не публиковать необработанный вывод. В [выдержках](raw-results/) тестовые протоколы сокращены до имён, результатов, ревизии и сводок. В выгрузке происхождения исключены идентификаторы запуска и выпуска, значения, ссылки на строки и ключи источника. Прочие JSON содержат агрегаты, сигнатуры SQL, планы и статусы. Для сравнения повторов использовать состав, хеши и семантику, время исполнения и случайные идентификаторы меняются. Для синтаксической проверки диаграмм после установки Mermaid 11 и jsdom в отдельном каталоге можно выполнить `node check_diagrams.mjs <путь-к-architecture-before-after.md>` со [скриптом](scripts/check_diagrams.mjs), скопированным рядом с node_modules.
