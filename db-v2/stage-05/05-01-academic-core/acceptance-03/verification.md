# Воспроизведение приёмки

Проверка проходит в одноразовых кластерах PostgreSQL 16.12 на loopback. Нужен локальный запуск серверных утилит, включая initdb, pg_ctl, pg_dump, pg_restore, pg_basebackup и pg_verifybackup. Существующий экземпляр, его роли, базы и параметры подключения не используются. Выполняйте команды в новой папке вне любого Git-репозитория, под обычным пользователем. Оставляйте свободный диск для временных копий и журналов.

## Проверенные исходники

| Пара | Продукт | Исследование |
|---|---|---|
| Начало проверки, ветка `codex/stage-05-1-3-fixes` | `8000cceb80313efd7324dd07d828f34fe60b23e0` | `3faa5d660f5d834c167ab37b48c7681482b4b2c4` |
| Схема 0012 после первого исправления | `118f6c1d8c9995a7065d015fafcc83d4d4e4e47d` | `8296fc625771eacf338c63f19bb638ee70884d4f` |
| Повтор 0012 с картами источников | `5423b7a610698c7a331e4a76e46748278a3358f5` | `0f07c54669229b0923ef196db41af5b6e7ad78ca` |
| Проверка 0013 и настройки | `08ca682b0aa921f7231a44415d4ac391b0566833` | `9ee240bd15f77b0725ec0dedba8b63e4b3405570` |

Итоговые версии фиксирует [квитанция полного запуска](results/run.json). Коммит с опубликованными результатами закономерно идёт после коммита программы испытаний. Результаты промежуточных версий лежат в [initial](initial). Одну серию нельзя собирать из журналов разных ревизий.

## Повтор из чистых клонов

Пример для PowerShell и Python 3.11.9. Сначала задайте `ANDROMEDA_DB2_PG_BIN` с адресом каталога bin локальной PostgreSQL 16.12. Команды рассчитаны на пустую папку. Для просмотра и проверки опубликованных результатов оставьте один клон research на вершине ветки.

```powershell
$branch = 'codex/stage-05-1-3-acceptance'
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda.git product
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda-db-research.git research
$part = 'db-v2/stage-05/05-01-academic-core/acceptance-03'
$report = Join-Path (Resolve-Path research) $part
$run = Get-Content "$report/results/run.json" -Raw -Encoding utf8 | ConvertFrom-Json
git -C product switch --detach $run.product
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda-db-research.git runner
git -C runner switch --detach $run.research
$lab = Join-Path (Resolve-Path runner) $part
$product = (Resolve-Path product).Path
foreach ($repo in @('product','research','runner')) {
    if (git -C $repo status --porcelain) { throw 'Checkout has changes' }
    git -C $repo fsck --connectivity-only
    if ($LASTEXITCODE) { throw 'Incomplete clone' }
}
python -m venv lab-env
$python = (Resolve-Path lab-env/Scripts/python.exe).Path
$env:PATH = "$(Split-Path $python -Parent);$env:PATH"
& $python -m pip install pytest==8.3.4 sqlalchemy==2.0.36 alembic==1.14.0 "psycopg[binary]==3.3.4" setuptools==80.10.2 wheel==0.45.1
if ($LASTEXITCODE) { throw 'Dependencies failed' }
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:ANDROMEDA_DB2_TMP = (New-Item -ItemType Directory -Path scratch).FullName
$env:TMP = $env:TEMP = $env:ANDROMEDA_DB2_TMP
$env:DATABASE_URL = $env:AUDIT_ADMIN_DSN = $env:AUDIT_TEMPLATE_DB = $env:ANDROMEDA_DB2_URL = $null
$env:PYTEST_ADDOPTS = $env:PYTEST_PLUGINS = $env:PYTHONPATH = $null
& "$env:ANDROMEDA_DB2_PG_BIN/postgres.exe" --version
& $python -B "$lab/run.py" $product private
if ($LASTEXITCODE) { throw 'See the first failed job in private' }
& $python -B "$lab/collect.py" private verified
if ($LASTEXITCODE) { throw 'Evidence rejected' }
```

[run.py](run.py) по умолчанию выполняет всё последовательно. `collection` сохраняет точные имена тестов, затем проверяются каталог, прикладные роли, прежние тесты, новые независимые сценарии, нагрузка и четыре порядка запуска. Повтор совпадает с обычным порядком. Перемешивание использует seed 513. Для параллельной проверки сначала выполните `collection`, затем запустите непересекающиеся задания в отдельных процессах с общим закрытым каталогом журналов. Параллелить отдельные тесты на общих ролях кластера не требуется. Для измерения времени оставьте один процесс.

[collect.py](collect.py) сверяет коды возврата, контрольные суммы файлов, чистую ревизию проверяющего, сочетание двух SHA, ожидаемые тесты и порядок. Новая выборка должна включать все старые продуктовые тесты. Предыдущий независимый набор запускается по его зафиксированному списку положительных случаев. Специально снят с положительной серии один исторический сценарий `test_nf08_validate_idempotency_ignores_coverage_criteria_change`. Он требует воспроизвести ошибку, разрешить свободный текст и принять старую квитанцию при смене критерия. Вместо этого проверяются отклонение свободного текста, равный набор в другом порядке и конфликт на новом составе. См. `test_nf01_nf08_exact_set_difference_replay_and_conflict` и [сценарии покрытия](../remediation-02/regression-tests/test_coverage.py). Отдельно проверяются два исхода восстановления, которые в старом файле миграционного теста привязаны к прежней ревизии. Сохраняйте журналы локально. Публикации подлежат только проверенные агрегаты. Режим `--working` нужен для отладки и не годится для подтверждения приёмки.

## Проверки вне основной серии

```powershell
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda.git prior
git -C prior switch --detach 5423b7a610698c7a331e4a76e46748278a3358f5
& $python -B "$lab/replay_0012.py" prior $product comparison
if ($LASTEXITCODE) { throw 'Paired regression mismatch' }
& $python -B "$lab/run.py" prior registry-prior registry
if ($LASTEXITCODE) { throw 'Registry comparison failed' }
& $python -B "$lab/collect.py" registry-prior registry-verified registry
if ($LASTEXITCODE) { throw 'Registry evidence rejected' }
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda.git registry
git -C registry switch --detach 08ca682b0aa921f7231a44415d4ac391b0566833
& $python -B "$lab/capacity.py" registry lookups "private/lookups-0013.json"
if ($LASTEXITCODE) { throw 'Reference index measurement failed' }
foreach ($mode in @('bounded','paired','lookups','universities')) {
    & $python -B "$lab/capacity.py" $product $mode "private/$mode.json"
    if ($LASTEXITCODE) { throw "Capacity test failed $mode" }
}
```

[replay_0012.py](replay_0012.py) берёт девять проверок из нового продукта и исполняет одну и ту же копию файлов на обеих версиях. Проверяются точные имена, ожидаемые признаки отказов и успешный повтор. [registry.py](registry.py) сравнивает форму чтения одинаковых типов. [capacity.py](capacity.py) отдельно повторяет ограниченный выпуск, сравнивает построчную запись и пакетную запись в порядке ABBA, измеряет число просмотренных строк манифеста до первых зафиксированных вставок и создаёт 30 полноразмерных вузов. Сокращённый режим `smoke` предназначен только для разработки.

## Исходная проверка

[Оригинальная программа](../hardening-03/run.py) запускается той же командой с двумя путями в свежей паре исходных клонов 0011. Измерения `bench large` повторены отдельно. Скрипты [collect_baseline](initial/collect_baseline.py) и [collect_quiet](initial/collect_quiet.py) принимают путь к частным журналам первой и второй серии соответственно. Первый пишет в `initial/baseline`, используйте отдельную рабочую копию для пересчёта. Второй выводит JSON. Для сравнения `bounded` и `paired` на продукте 0011 взят измеритель из `0f07c54`.

[Пробы](initial/probes.py) выполняются из `backend/db_v2` исходного продукта с путями продукта и `re-audit/reproduction-tests` в PYTHONPATH. Передайте путь к чистому продукту через `ANDROMEDA_PRODUCT_ROOT`. [AC-09](ac09.md) и [AC-10](ac10.md) разбирают собственные отрицательные сценарии. МГТУ использует закреплённые открытые входы из продукта. Срезы ИТМО и УрФУ проверяются на их собственных источниках. Все добавленные организации, совместные договоры, полные популяции, новые предметные типы и непубликуемые ветви истории искусственные.

Отдельно проверялись физическое восстановление до контрольной точки в локальном режиме с fsync и логический перенос в другую базу с уже подготовленными ролями. [Смешанное восстановление](restore-extension.md) охватывает как историческое основание выпуска, так и загруженный позже тип. Эти испытания не устанавливают RPO, RTO, доступность или соответствие конфигурации какой-либо действующей инсталляции.

## Дополнительный сценарий Campus

После фиксации программы из 27 заданий появился ещё один самостоятельный потребитель. [Его проверка](comparisons/campus/test_feed.py) использует неизменённые вспомогательные функции основной серии. У [отдельной квитанции](comparisons/feed.json) собственный SHA research. Продукт для обеих серий одинаков. Для запуска в рабочем каталоге предыдущего примера выполните следующие команды.

```powershell
$feed = Get-Content "$report/comparisons/feed.json" -Raw -Encoding utf8 | ConvertFrom-Json
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda-db-research.git feed
git -C feed switch --detach $feed.trees.research
$test = Join-Path (Join-Path (Resolve-Path feed) $part) 'comparisons/campus/check.py'
& $python -B $test $product private-feed
if ($LASTEXITCODE) { throw 'Campus feed failed' }
& $python -B "$report/verify_pack.py" $product
if ($LASTEXITCODE) { throw 'Published evidence rejected' }
```

[Проверка комплекта](verify_pack.py) требует полных историй обоих репозиториев и файлов результатов. Она сверяет границы diff и происхождение испытаний, ссылки на локальные артефакты и объекты Git, исторические колонки обеих матриц, каждый порядок тестов, ключевые итоги экспериментов и отсутствие изменений исходников после испытаний. Если сохранились исходные закрытые журналы конкретного опубликованного запуска, повторно вызовите `collect.py` из его ревизии и передайте новый каталог в `verify_pack.py --reduced` вместе с путём к продукту. Для другой машины времена и контрольные суммы некоторых новых синтетических объектов могут отличаться.
