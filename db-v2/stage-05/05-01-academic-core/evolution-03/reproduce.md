# Воспроизведение на PostgreSQL 16.12

Использованы Windows, PowerShell 7, Python 3.11.9, PostgreSQL 16.12 с btree_gist и штатными утилитами PostgreSQL. Нужна полная история product для проверки закреплённых объектов Git. Каждый тестовый процесс создаёт одноразовый кластер на loopback. Нужны короткий локальный путь, свободное место и права запуска локальных бинарных файлов. Работать в новом каталоге и виртуальном окружении. Не указывать существующую БД. Сырые журналы остаются локально, в них могут оказаться параметры подключений.

~~~powershell
$w = (Get-Location).Path
$ErrorActionPreference = 'Stop'
if ($env:AUDIT_ADMIN_DSN -or $env:AUDIT_TEMPLATE_DB) { throw 'Disposable clusters only' }
$env:DATABASE_URL = $env:ANDROMEDA_DB2_URL = $env:ANDROMEDA_DB2_ADMIN_DSN = $null
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:ANDROMEDA_DB2_PG_BIN = '<PG-16.12-bin>'
& "$env:ANDROMEDA_DB2_PG_BIN/postgres.exe" --version
$env:ANDROMEDA_DB2_TMP = $env:TEMP = $env:TMP = (New-Item -ItemType Directory "$w/tmp").FullName
git clone --branch codex/stage-05-1-3 https://github.com/artemnoor/andromeda.git product
git -C product checkout --detach b66b6b69f4e9d73db89c6b7ddc5efdd67da537f0
git clone --local product before
git -C before checkout --detach ebcd50f4ff25bb145d6c88aa6d04bd8ce4b4cfc5
git clone --branch codex/stage-05-1-3 https://github.com/artemnoor/andromeda-db-research.git research
python -m venv .venv
$py = "$w/.venv/Scripts/python.exe"
& $py -m pip install pytest==8.3.4 sqlalchemy==2.0.36 alembic==1.14.0 'psycopg[binary]==3.3.4'
$s = "$w/research/db-v2/stage-05/05-01-academic-core"
$u = "$s/evolution-03"
$a = "$s/independent-audit-02"
$m = "$s/remediation-02"
function Select-EvolutionCheckout([string]$name) {
    $env:ANDROMEDA_PRODUCT_ROOT = "$w/$name"
    $env:PYTHONPATH = "$w/$name/backend/db_v2;$s/re-audit/reproduction-tests"
    Set-Location "$w/$name/backend/db_v2"
}
Select-EvolutionCheckout before
& $py "$a/boundaries.py" > "$w/before.json"
& $py "$a/bounded.py" > "$w/bounded-base.jsonl"
& $py "$u/fleet.py" > "$w/fleet-before.log"
& $py "$a/profile_queries.py" > "$w/base-probe.json"
& $py "$s/re-audit/scripts/benchmark_reaudit.py" > "$w/base-bench.json"
~~~

В boundaries.py сначала воспроизводятся IA-01, IA-02 и IA-04. Только затем в одноразовой БД применяется экспериментальная накладка. Для IA-03 повторить пару из [tests.md](tests.md) в исходном клоне. Ожидается ошибка мигратора. Остальные ненулевые коды нужно разобрать до интерпретации результатов. Контрольные замеры прежней версии доступны в [материалах независимой проверки](../independent-audit-02/results/product.json).

~~~powershell
Select-EvolutionCheckout product
foreach ($order in 'normal','repeat','reverse','shuffle') {
    & $py "$u/run_order.py" "$w/product" $order --seed 513 *> "$w/$order.log"
    if ($LASTEXITCODE) { throw "Failed $order" }
}
& $py "$u/accept.py" inventory > "$w/inventory.json"
& $py "$u/accept.py" positive *> "$w/positive.log"
& $py "$u/digest_0513.py" > "$w/compat.json"
& $py "$m/scripts/scope_sweep.py" > "$w/scope_sweep.json"
& $py "$s/re-audit/scripts/provenance_audit.py" > "$w/provenance_audit.json"
& $py "$u/campus/experiment.py" > "$w/campus.json"
$original = $env:PYTHONPATH
$env:PYTHONPATH = "$w/product/backend/db_v2/tests;$original"
& $py -m pytest -vv "$a/writer_zone.py" *> "$w/zone.log"
$env:PYTHONPATH = $original
& $py "$u/fleet.py" > "$w/fleet-after.log"
& $py "$u/fleet_compare.py" "$w/fleet-before.log" "$w/fleet-after.log" > "$w/fleet.json"
& $py "$u/periods.py" > "$w/periods.json"
& $py "$u/measure.py" > "$w/measured.json"
& $py "$a/bounded.py" > "$w/bounded.jsonl"
& $py "$s/re-audit/scripts/benchmark_reaudit.py" > "$w/bench.json"
& $py "$u/collect.py" $w --dest "$w/repeated"
& $py "$u/collect.py" $w --dest "$w/repeated" --suites
& $py "$u/check.py" "$w/product"
git -C "$w/product" status --porcelain
~~~

Проверять код возврата каждой команды. Предпочтителен последовательный запуск измерений без соседних нагрузок. В рамках разработки некоторые прогоны проходили параллельно в независимых кластерах. collect.py сверяет все количества со старым аудитом, порядок и полноту тестов. check.py проверяет поставленные материалы. performance.py строит таблицы из сохранённых результатов. matrix.py генерирует текущие CSV из исторических критериев. Для плана до уточнения кардинальности использовать отдельный клон 4f8997e и [методику масштабирования](fleet.md).

## Перенос тестовой базы

Для штатной установки действуют [инструкции product](https://github.com/artemnoor/andromeda/blob/b66b6b69f4e9d73db89c6b7ddc5efdd67da537f0/backend/db_v2/README.md). Миграции выполняются только для маркированной тестовой или CI-базы с проверкой имени, версии, окружения и полномочий. На изолированной копии остановить запись, сохранить исходные настройки и дамп, испытать восстановление. Выполнить upgrade head и повторить его. Проверить одну строку 0010_snapshot в db2_meta.alembic_version_db2, сверить исходные digest, проверить карантин [диагностическим запросом](ingest.md) и разобрать несовпадения. Не переоткрывать завершённые попытки, не присваивать прежним выпускам новый seal. Старые черновики с несовместимыми строками продолжать преемником. Обратная миграция не предусмотрена. При неудаче сохранить диагностические данные и восстановить исходный дамп в отдельной базе.

Сценарии миграции охватывают наполненные версии 0005, 0006 и 0008. Один прогон исторического writer_zone.py считается успешным, когда исходные хеши сохранены и проверка явно видит невозможность воспроизвести другой незафиксированный пояс. Это отрицательный контроль.

## Сопоставление на одном стенде

Для воспроизведения промежуточного сравнения 97e1002 создать дополнительный клон командой git clone --local product candidate и выбрать в нём 97e1002. Затем последовательно запустить одни и те же сценарии на исходном и итоговом SHA. На данном стенде старый кластер создавался с Europe/Moscow. Для сравнения прежнего digest нужны такие же настройки локального кластера. В основной проверке F-11 оба пояса указаны явно.

~~~powershell
Set-Location $w
git clone --local product candidate
git -C candidate checkout --detach 97e10028e15da15c2a334c8724a9aaf22782a3ec
foreach ($label in 'old','new') {
    if ($label -eq 'old') { Select-EvolutionCheckout before } else { Select-EvolutionCheckout candidate }
    git rev-parse HEAD > "$w/$label.sha"
    & $py "$m/scripts/probe.py" > "$w/$label-probe.json"
    & $py "$s/re-audit/scripts/benchmark_reaudit.py" > "$w/$label-bench.json"
}
& $py "$u/paired.py" $w "$w/repeated"
& $py "$u/large.py" > "$w/large.json"
& $py "$u/validation_cost.py" > "$w/cost.json"
Select-EvolutionCheckout product
& $py "$u/cardinality.py" > "$w/cardinality.json"
& $py "$u/validation_cost.py" > "$w/cost-final.json"
git rev-parse HEAD > "$w/new.sha"
foreach ($label in 'old','new') {
    if ($label -eq 'old') { Select-EvolutionCheckout before } else { Select-EvolutionCheckout product }
    git rev-parse HEAD > "$w/$label.sha"
    & $py "$m/scripts/probe.py" > "$w/$label-probe.json"
    & $py "$s/re-audit/scripts/benchmark_reaudit.py" > "$w/$label-bench.json"
}
foreach ($label in 'old','new') {
    if ($label -eq 'old') { Select-EvolutionCheckout before } else { Select-EvolutionCheckout product }
    & $py "$a/bounded.py" > "$w/$label-bounded.jsonl"
}
& $py "$u/paired.py" $w "$w/repeated"
~~~

В large.py отдельно измеряются функции на одном черновике без двух предыдущих выпусков. В validation_cost.py замер идёт в штатной последовательности 1 479, 3 479, 10 479. Включены локальные счётчики pg_stat_xact_user_functions в тестовой базе. Их накладные расходы входят в диагностические измерения. Времена вложенных функций нельзя складывать с временем вызывающей функции.

## Промежуточные сборки

**Нужна новая тестовая БД**, если уже разворачивалась промежуточная версия рабочей миграции 0010 на 4f8997e или 97e1002. На ней upgrade head вернёт успех без замены функции, так как номер ревизии совпадает. Сравнение обновления с существующими данными выполняется от опубликованной 0008 или предшествующих версий. Исходные данные и исходные копии старых аудитов сохранять без изменений.
