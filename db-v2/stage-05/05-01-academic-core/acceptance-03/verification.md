# Воспроизведение приёмки

Проверка проходит в одноразовых кластерах PostgreSQL 16.12 на loopback. Нужен локальный запуск серверных утилит, включая initdb, pg_ctl, pg_dump, pg_restore, pg_basebackup и pg_verifybackup. Существующий экземпляр, его роли, базы и параметры подключения не используются. Выполняйте команды в новой папке вне любого Git-репозитория, под обычным пользователем. Оставляйте свободный диск для временных копий и журналов.

## Проверенные исходники

| Пара | Продукт | Исследование |
|---|---|---|
| Начало проверки, ветка `codex/stage-05-1-3-fixes` | `8000cceb80313efd7324dd07d828f34fe60b23e0` | `3faa5d660f5d834c167ab37b48c7681482b4b2c4` |
| Схема 0012 после первого исправления | `118f6c1d8c9995a7065d015fafcc83d4d4e4e47d` | `8296fc625771eacf338c63f19bb638ee70884d4f` |
| Повтор 0012 с картами источников | `5423b7a610698c7a331e4a76e46748278a3358f5` | `0f07c54669229b0923ef196db41af5b6e7ad78ca` |
| Проверка 0013 и настройки | `08ca682b0aa921f7231a44415d4ac391b0566833` | `9ee240bd15f77b0725ec0dedba8b63e4b3405570` |
| Проверка 0014 до дополнительных контрпримеров | `ca2276fd8689e73a39c0e8e537486e6e1f28ffbe` | `51dd30b60fc6f6e3c10a823d6ffac90a18bd2b88` |
| Первый полный прогон 0015 | `2ed6eb1be346424871181ab88265374df024645c` | `a6ddb5808cd23ccc6a82eb740b6aa1045e278282` |
| Первый вариант практикума 0015 | `2ed6eb1be346424871181ab88265374df024645c` | `75d76faf64682050c0841d7d6d59800b7066db5c` |
| Проверка 0015 и SDK до повторов миграции | `cda2e91f975986e3e4cc92dd148d7002deec6e58` | `6c4f4b8c852cdaba5d4ed74ff0e9ebb4e6eb8573` |
| Проверка 0015 с повтором миграции | `ac5f417d057c88634491b15ff8811ac955bca56d` | `91c568191fdd8fbe9f5bdf7a37be23e512776626` |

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
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda.git manifest
git -C manifest switch --detach ca2276fd8689e73a39c0e8e537486e6e1f28ffbe
& $python -B "$lab/replay_0012.py" manifest $product comparison-0014
if ($LASTEXITCODE) { throw 'Receipt and supplier comparison failed' }
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda.git files
git -C files switch --detach e5ec12cbbdedf20b66b095d0a7dff0173f0ab2cc
& $python -B "$lab/replay_0012.py" files $product comparison-files
if ($LASTEXITCODE) { throw 'Named file comparison failed' }
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda.git registry
git -C registry switch --detach 08ca682b0aa921f7231a44415d4ac391b0566833
& $python -B "$lab/capacity.py" registry lookups "private/lookups-0013.json"
if ($LASTEXITCODE) { throw 'Reference index measurement failed' }
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda.git baseline
git -C baseline switch --detach 8000cceb80313efd7324dd07d828f34fe60b23e0
foreach ($mode in @('bounded','paired')) {
    & $python -B "$lab/capacity.py" baseline $mode "private/$mode-0011.json"
    if ($LASTEXITCODE) { throw "Baseline test failed $mode" }
}
foreach ($mode in @('bounded','paired','lookups','universities')) {
    & $python -B "$lab/capacity.py" $product $mode "private/$mode.json"
    if ($LASTEXITCODE) { throw "Capacity test failed $mode" }
}
```

[replay_0012.py](replay_0012.py) выбирает [девять случаев для 0012](comparisons/cases.json) или [одиннадцать для 0014](comparisons/cases-0014.json) по SHA предыдущей версии. Для каждой пары используется одна и та же копия тестов из нового продукта. Проверяются точные имена, ожидаемые признаки отказов и успешный повтор. [registry.py](registry.py) сравнивает форму чтения одинаковых типов. [capacity.py](capacity.py) отдельно повторяет ограниченный выпуск, сравнивает построчную запись и пакетную запись в порядке ABBA, измеряет число просмотренных строк манифеста до первых зафиксированных вставок и создаёт 30 полноразмерных вузов. Сокращённый режим `smoke` предназначен только для разработки.

## Исходная проверка

[Оригинальная программа](../hardening-03/run.py) запускается той же командой с двумя путями в свежей паре исходных клонов 0011. Измерения `bench large` повторены отдельно. Скрипты [collect_baseline](initial/collect_baseline.py) и [collect_quiet](initial/collect_quiet.py) принимают путь к частным журналам первой и второй серии соответственно. Первый пишет в `initial/baseline`, используйте отдельную рабочую копию для пересчёта. Второй выводит JSON. Окончательные измерения `bounded` и `paired` выполнены на 0011 и 0015 одним и тем же скриптом `capacity.py` из ревизии программы в `results/run.json`. Для прежней редакции 0013 этим же скриптом повторён опыт `lookups`. Каждая серия развёртывает собственный кластер.

[Пробы](initial/probes.py) выполняются из `backend/db_v2` исходного продукта с путями продукта и `re-audit/reproduction-tests` в PYTHONPATH. Передайте путь к чистому продукту через `ANDROMEDA_PRODUCT_ROOT`. [AC-09](ac09.md) и [AC-10](ac10.md) разбирают собственные отрицательные сценарии. МГТУ использует закреплённые открытые входы из продукта. Срезы ИТМО и УрФУ проверяются на их собственных источниках. Все добавленные организации, совместные договоры, полные популяции, новые предметные типы и непубликуемые ветви истории искусственные.

Отдельно проверялись физическое восстановление до контрольной точки в локальном режиме с fsync и логический перенос в другую базу с уже подготовленными ролями. [Смешанное восстановление](restore-extension.md) охватывает как историческое основание выпуска, так и загруженный позже тип. Эти испытания не устанавливают RPO, RTO, доступность или соответствие конфигурации какой-либо действующей инсталляции.

## Консольная программа и проверка Python

В отдельной временной папке [onboarding.py](comparisons/onboarding.py) собирает пакет и устанавливает его в частный префикс. Программа проверяет в точности аргументы из русской инструкции, запускает установленную команду и сравнивает содержимое файлов. Создание карты не даёт разрешения на запись. В первом отладочном опыте способ установки с `--target` не предоставил исполняемый файл Windows. В проверку принят вариант `--prefix` с контролем пути загруженного пакета.

[quality.py](comparisons/quality.py) использует точный Ruff из `backend/pyproject.toml`, проверяет исключительно `backend/db_v2` в двух клонах и повторяет проверку с пустым перечнем исключений. Пакеты для запуска базы остаются в своём окружении.

```powershell
& $python -B "$lab/comparisons/onboarding.py" $product
if ($LASTEXITCODE) { throw 'Installed command failed' }
& $python -m venv lint-tools
& "lint-tools/Scripts/python.exe" -m pip install --no-deps ruff==0.16.10
if ($LASTEXITCODE) { throw 'Project Ruff unavailable' }
& $python -B "$lab/comparisons/quality.py" lint-tools/Scripts/ruff.exe baseline $product
if ($LASTEXITCODE) { throw 'Project Ruff failed' }
```

[Результат инструкции](comparisons/onboarding.json) и [сравнение диагностики](comparisons/quality.json) содержат агрегаты. Число замечаний на исходной версии зависит от базового каталога импортов. При отдельном `pyproject.toml` корнем проверки нового модуля служит `backend/db_v2`. Проверку следует запускать, как в скрипте, из `backend`. Старые миграции по-прежнему проверяются по содержимому.

## Дополнительный сценарий Campus

После проверки 0014 к программе из 27 заданий добавлена независимая поставка в уже занятый канал Campus. [Его проверка](comparisons/campus/test_feed.py) использует неизменённые вспомогательные функции основной серии. [Отдельная квитанция](comparisons/feed.json) фиксирует SHA research и продукта. Продукт для обеих серий одинаков. Для запуска в рабочем каталоге предыдущего примера выполните следующие команды.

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

## Отдельная практическая проверка с нуля

Для [упражнения с новым типом](new-type.md) не требуется прогонять основную серию. Достаточно подготовить чистые клоны и окружение по первому разделу. Вызов `comparisons/trails.py` создаёт отдельную БД. Для точного повтора опубликованного опыта можно дополнительно взять копию исследования на SHA из `comparisons/trails.json`, поле `trees.research`. Используйте её каталог вместо `$report` в упражнении.

Первая локальная попытка сравнить ответ по ID с ответом на запрос действующего выпуска целиком дала ошибку в проверке. Функция [чтения активного выпуска](https://github.com/artemnoor/andromeda/blob/2ed6eb1be346424871181ab88265374df024645c/backend/db_v2/andromeda_db2/sql/0005_publication.sql#L1238-L1239) добавляет сведения об активации. Проверяем точное совпадение множества трёх добавленных полей, статус и равенство всех остальных значений ответу по ID. Позже повторно запрашиваем каждый выпуск по ID и сравниваем с сохранённым полным ответом того же метода. Исправленная проверка пройдена локально и в [чистых опубликованных клонах](comparisons/trails.json). Четыре блока подготовки данных выполнены отдельно из той же версии продукта. Этот новый сценарий считается отдельно от основной серии, Campus и прогона команд в установленном пакете.

## Идентичность повторной поставки файла

Третья серия `replay_0012.py` проверяет шесть сочетаний из [одного внешнего сценария](comparisons/test_0513_supplied_files.py). Сохраняя байты, ключ, поставщика, MIME и редакцию, тест изменяет время на одну микросекунду, имя файла или название набора. Проверяются прерванная и завершённая попытки. В первой реализации SDK [e5ec12c](https://github.com/artemnoor/andromeda/blob/e5ec12cbbdedf20b66b095d0a7dff0173f0ab2cc/backend/db_v2/EXTENSIONS.md) инструкция предлагала передавать только контрольную сумму байтов. В текущей [версии SDK](https://github.com/artemnoor/andromeda/blob/ac5f417d057c88634491b15ff8811ac955bca56d/backend/db_v2/andromeda_db2/sources.py) поставки принимаются через `claim_files`. Драйвер учитывает различие интерфейсов. Условия успешности одинаковы в обоих запусках. У старой версии фиксируется и конкретный неверный результат, после чего ожидаемая ошибка отсутствует. У новой версии дополнительно проверяется отсутствие лишнего наблюдения.

Во время разработки отдельно проверена попытка передать ранее зарегистрированный файл после редактирования содержимого в объекте регистрации. В первом варианте обёртки она проходила. Окончательный вариант принимает только захваченные файлы и получает идентификаторы заново. Тест `test_file_input_cannot_substitute_bytes_on_an_old_artifact` проверяет отказ до открытия попытки. Первые две ошибки повтора воспроизводились локально ещё до парной серии. [Проверка трёх изменений](comparisons/cases-files.json) выделена из общего числа продуктовых тестов.

## Полнота парных отчётов и история карт

После основной проверки выполните `& $python -B "$report/check_pairs.py" $product`. Для четырёх серий ожидаются четыре принятые исходные сводки и по семь отклонённых производных. Подмена имени сохраняет число тестов и повторяется сразу в двух запусках. Для проверки пустого списка используются копии словарей. Файлы на диске не изменяются.

В версии 83e419d шесть проверок изменений метаданных прошли на исправленном SDK. Ревью выявило отдельную неточность лабораторной метки карты. В [общем помощнике](comparisons/file_feed.py) теперь сравнивается записанная ревизия с ожидаемой. В публичной сводке сохраняются только тип и номер схемы. Полная ревизия внутри опыта включает контрольную сумму карты, правил разбора и использованных привязок. На маршрутах ожидаются `ext_trail@1`, `ext_trail@1`, `ext_trail@2`, в Campus — `ext_helpdesk@1`, `ext_service@1`, `ext_service@2`.

## Повторное сравнение импорта и полной публикации

Для [четырёх последовательных измерений](comparisons/balanced.json) использованы отдельные каталоги вне клонов. Нужен также клон `baseline` из раздела выше. Последовательность можно воспроизвести на тех же исходниках в том же окружении. Не запускайте другие измерения БД одновременно.

~~~powershell
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda-db-research.git reference
git -C reference switch --detach 3faa5d660f5d834c167ab37b48c7681482b4b2c4
$oldLab = 'reference/db-v2/stage-05/05-01-academic-core/hardening-03'
foreach ($name in @('base1','main','repeat','base2')) {
    if ($name.StartsWith('base')) {
        & $python -B "$oldLab/run.py" baseline "private/$name" bench large
        if ($LASTEXITCODE) { throw "Failed $name" }
        & $python -B "$lab/initial/collect_quiet.py" "private/$name" |
            Set-Content -Encoding utf8 "private/$name.json"
    } else {
        & $python -B "$lab/run.py" $product "private/$name" bench large
        if ($LASTEXITCODE) { throw "Failed $name" }
        & $python -B "$lab/collect.py" "private/$name" "reduced-$name" bench large
    }
    if ($LASTEXITCODE) { throw "Invalid results for $name" }
}
~~~

В отчёте `base1` и `base2` содержат по две сводки `benchmark` и `large`. Первое измерение `main` вошло в [основную серию](results/run.json). Второе, `repeat`, хранится вместе с обеими сводками 0011 и собственной квитанцией запуска. Время следующей попытки будет другим. Для сопоставления проверяйте идентичность входа и результатов, а затем сравнивайте время.

Отдельно [проверяющий инструмент](verify_pack.py) требует точный перечень файлов итогового экспорта, проверяет имена тестовых функций по исходному коду обеих сторон и сверяет порядок конкретных параметризованных случаев. После фиксации программы можно добавить её отчёты, матрицы, выводы и уточнение офлайн-проверки. Изменение кода экспериментов, шаблонов, входных таблиц, карт и исполненной инструкции запуска требует нового прогона.

## Дополнительная проверка блокировок миграции

[Отклонённая серия](initial/deadlock-cda2e91.json) относится к `cda2e91` и `6c4f4b8`. В повторном прогоне при переходе с 0005 обнаружен SQLSTATE `40P01`. Одна транзакция ожидала `AccessExclusiveLock` на отношении, другая — `ShareLock` на транзакции. Причина возникновения второго участника из журнала клиента неизвестна. [Новые тесты](https://github.com/artemnoor/andromeda/blob/ac5f417d057c88634491b15ff8811ac955bca56d/backend/db_v2/tests/test_0513_migration_retry.py) создают тот же конфликт детерминированно. Второй случай проверяет два одновременных запуска одного плана.

~~~powershell
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda.git previous-migrator
git -C previous-migrator switch --detach cda2e91f975986e3e4cc92dd148d7002deec6e58
& $python -B "$lab/replay_0012.py" previous-migrator $product comparison-migration
if ($LASTEXITCODE) { throw 'Upgrade retry comparison failed' }
~~~

Исправление `ac5f417` повторяет [всю отменённую транзакцию](https://www.postgresql.org/docs/16/mvcc-serialization-failure-handling.html) при однозначном ответе PostgreSQL. Отказ по ограничениям данных, потеря соединения или неясный результат фиксации обрабатываются отдельно. Четвёртая сводка добавляет к проверке комплекта ещё семь отрицательных копий. Всего проверяются четыре серии и 28 изменённых копий.

## Регистрация типов без параллельной нагрузки

Для оценки числа отношений и времени точечного чтения выполните [тот же сценарий](registry.py) на паре изолированных кластеров после остальных испытаний. Используйте тот же программный комплект `$lab` и его клон 0012 из раздела выше либо создайте новый клон по приведённым командам. В первом случае задайте версию `5423b7a` явно. Для второго достаточно выполнить в PowerShell

~~~powershell
git clone --branch $branch --single-branch https://github.com/artemnoor/andromeda.git registry-0012
git -C registry-0012 switch --detach 5423b7a610698c7a331e4a76e46748278a3358f5
foreach ($version in @('0012','0015')) {
    $source = if ($version -eq '0012') { 'registry-0012' } else { $product }
    & $python -B "$lab/run.py" $source "private/alone-$version" registry
    if ($LASTEXITCODE) { throw "Registry failed $version" }
    & $python -B "$lab/collect.py" "private/alone-$version" "alone-$version" registry
    if ($LASTEXITCODE) { throw "Unexpected registry result $version" }
}
~~~

В [отдельной сводке](comparisons/registry-alone.json) разделы `0012` и `0015` содержат по три объекта из `run.json`, `checks.json` и `registry.json` каждого каталога с собранными данными.
