# Как проверить результат 0017

Все команды выполняются в отдельной пустой папке вне Git. Проверялись Windows, PowerShell 7, Python 3.11.9 и PostgreSQL 16.12. Для исходников нужны оба репозитория со всей историей рабочей ветки. В примерах используются только клоны и одноразовые кластеры на loopback. Укажите в `ANDROMEDA_DB2_PG_BIN` каталог с `postgres.exe`, `initdb.exe`, `pg_dump.exe`, `pg_restore.exe` и остальными утилитами PostgreSQL 16.12. Предварительная сверка самих отчётов обходится без запущенного сервера.

## 1. Получить программу и проверить уже опубликованные материалы

```powershell
$ErrorActionPreference = 'Stop'
$branch = 'codex/stage-05-1-3-acceptance'
$part = 'db-v2/stage-05/05-01-academic-core/acceptance-03'
$github = 'https://github.com/artemnoor'
function Get-AcceptanceClone($repo,$name,$commit) {
    git clone --single-branch --branch $branch "$github/$repo.git" $name
    if ($LASTEXITCODE) { throw "Clone failed $name" }
    if ($commit) {
        git -C $name switch --detach $commit
        if ($LASTEXITCODE -or (git -C $name rev-parse HEAD) -ne $commit) { throw "Revision $name" }
    }
    git -C $name fsck --connectivity-only
    if ($LASTEXITCODE -or (git -C $name status --porcelain)) { throw "Checkout $name" }
}
Get-AcceptanceClone 'andromeda-db-research' 'report' $null
$reportCommit = git -C report log -1 --format=%H --diff-filter=A -- "$part/0017/results/run.json"
if ($LASTEXITCODE -or -not $reportCommit) { throw 'Missing archived verification' }
git -C report switch --detach $reportCommit
if ($LASTEXITCODE) { throw 'Report checkout' }
$reports = Join-Path (Resolve-Path report) $part
$run = Get-Content "$reports/0017/results/run.json" -Raw -Encoding utf8 | ConvertFrom-Json
Get-AcceptanceClone 'andromeda' 'product' $run.product
Get-AcceptanceClone 'andromeda-db-research' 'runner' $run.research
$lab = Join-Path (Resolve-Path runner) $part
$product = (Resolve-Path product).Path
python -m venv lab-env
if ($LASTEXITCODE) { throw 'Virtual environment failed' }
$python = (Resolve-Path lab-env/Scripts/python.exe).Path
$env:PATH = "$(Split-Path $python -Parent);$env:PATH"
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:PYTEST_ADDOPTS = $env:PYTEST_PLUGINS = $env:PYTHONPATH = $null
$env:DATABASE_URL = $env:AUDIT_ADMIN_DSN = $env:AUDIT_TEMPLATE_DB = $env:ANDROMEDA_DB2_URL = $null
$env:ANDROMEDA_DB2_TMP = (New-Item -ItemType Directory -Path scratch).FullName
$env:TMP = $env:TEMP = $env:ANDROMEDA_DB2_TMP
function Invoke-AcceptanceCheck {
    & $python -B @args
    if ($LASTEXITCODE) { throw "Failed $($args[0])" }
}
Invoke-AcceptanceCheck -m pip install pytest==8.3.4 sqlalchemy==2.0.36 alembic==1.14.0 "psycopg[binary]==3.3.4" setuptools==80.10.2 wheel==0.45.1
Invoke-AcceptanceCheck -m pip check
Invoke-AcceptanceCheck "$reports/verify_pack.py" $product
Invoke-AcceptanceCheck "$reports/check_inputs.py"
Invoke-AcceptanceCheck "$reports/check_pairs.py" $product
```

Для повторения именно этого выпуска сверьте [квитанцию](results/run.json) с исходником `723adedfc439d3f744a1d5190eb281f2e8233ab8` и программой `e146d12936f33102332e85b5b5c8ac6d1aafe185`. Клон `report` закрепляется на коммите, где впервые записан результат этого прогона. Так воспроизводится и соответствующая версия программы проверки. Серия [0016](../0016/README.md) хранится как промежуточный результат. Сводки 0015 остаются в родительской папке и отдельно проверяются [исходной программой для 0015](https://github.com/artemnoor/andromeda-db-research/tree/465b6dbb8387513c39eb79be764cda84c66e6dc4/db-v2/stage-05/05-01-academic-core/acceptance-03).

[verify_pack.py](../verify_pack.py) требует 44 файла результата, проверяет границы двух репозиториев и неизменность ранних миграций, старых таблиц приёмки, исходных тестов и программы запуска между выполнением и публикацией. [check_inputs.py](../check_inputs.py) проверяет параметризованные имена, пропуск файла и посторонние добавления. [check_pairs.py](../check_pairs.py) проверяет шесть серий сравнений, включая пустой список источников, подмену имени или отпечатка и перестановку ревизий.

## 2. Заново выполнить основную серию

```powershell
$pg = & "$env:ANDROMEDA_DB2_PG_BIN/postgres.exe" --version
if ($LASTEXITCODE -or $pg -notmatch '16\.12(\s|$)') { throw 'Expected PostgreSQL 16.12' }
Invoke-AcceptanceCheck "$lab/run.py" $product private
Invoke-AcceptanceCheck "$lab/collect.py" private verified
```

[run.py](../run.py) по умолчанию выполняет 27 заданий последовательно. Для одновременного запуска сначала выполните `collection` и дождитесь завершения. Затем запускайте непересекающиеся имена заданий в разных процессах с общей директорией журналов. В контрольном прогоне каждая из четырёх последовательностей тестов получала собственный кластер, каталог и базы. Во всех четырёх последовательностях должно быть по 328 одинаковых идентификаторов с учётом параметризации. Перемешивание использует seed 513. Два других процесса выполняли внешние проверки. Все прогоны, по которым сравнивается время, шли отдельно и последовательно.

[collect.py](../collect.py) сверяет деревья Git, имена тестов, их порядок, возврат процессов, содержимое файлов и контрольные значения. Запуск с `--working` нельзя использовать для приёмки. В частных журналах могут быть идентификаторы и параметры локальных процессов. Сохраняйте их вне Git. Импортированные документы, содержимое конфигурации и учётные данные не входят в отчёт.

Для новой серии сравнивайте инварианты. Измерения времени и рабочие идентификаторы отличаются. Параметр `verify_pack.py --reduced` подходит только для повторного извлечения тех же исходных журналов, из которых собран проверяемый пакет.

В [историческом наборе](../accept.py) сохранены 21 положительный сценарий. Старый пример NF-08 требовал принять смену критерия при том же ключе. Теперь отдельно проверяются эквивалентный повтор, точное покрытие и конфликт при подмене критерия. Для старых вариантов развёртывания используются прямые тесты обновления с данными, включая сценарий 0005 с исходным МГТУ. Подробности и происхождение исторических проб описаны в [программе 0015](../verification.md).

## 3. Сравнить шесть предыдущих реализаций с текущей

[replay_0012.py](../replay_0012.py) берёт тестовые функции из зафиксированных источников, копирует один и тот же файл во внешнюю временную папку, сверяет наборы имён, признаки ожидаемых ошибок и байты файла. Если старая реализация неожиданно проходит или причина отклонения отличается от ожидаемой, серия считается неуспешной. Каждый опыт создаёт свои базы.

```powershell
$revisions = [ordered]@{
    'v12' = '5423b7a610698c7a331e4a76e46748278a3358f5'
    'v14' = 'ca2276fd8689e73a39c0e8e537486e6e1f28ffbe'
    'files' = 'e5ec12cbbdedf20b66b095d0a7dff0173f0ab2cc'
    'locks' = 'cda2e91f975986e3e4cc92dd148d7002deec6e58'
    'v16' = 'a12c29dd16d9fcaf4d8752bbc764c8f62cff4aed'
    'pilot' = '28c81f8803fce669b88b98e9f133fc96e72620fb'
}
foreach ($key in $revisions.Keys) {
    Get-AcceptanceClone 'andromeda' $key $revisions[$key]
    Invoke-AcceptanceCheck "$lab/replay_0012.py" $key $product "matched-$key"
}
Invoke-AcceptanceCheck "$lab/run.py" v12 private-v12 registry
Invoke-AcceptanceCheck "$lab/collect.py" private-v12 verified-v12 registry
```

Сверьте [0012](comparisons/cases.json), [0014](comparisons/cases-0014.json), [файлы](comparisons/cases-files.json), [конкурирующие миграции](comparisons/cases-migration.json), [0016](comparisons/cases-0016.json) и [промежуточную 0017](comparisons/cases-pilot.json). Одинаковое имя ревизии в Alembic не означает, что промежуточный исходный код можно разворачивать. Пилот 28c81f8 нужен только для воспроизведения дефектов. Рабочий путь обновления начинается с опубликованной 0016 или более ранней ревизии.

## 4. Подключить новые наборы данных и проверить инструкции

```powershell
Get-AcceptanceClone 'andromeda' 'baseline' '8000cceb80313efd7324dd07d828f34fe60b23e0'
Invoke-AcceptanceCheck "$lab/comparisons/campus/check.py" $product private-campus
Invoke-AcceptanceCheck "$lab/comparisons/trails.py" $product private-trails
Invoke-AcceptanceCheck "$lab/comparisons/onboarding.py" $product
Invoke-AcceptanceCheck -m venv lint-tools
& "lint-tools/Scripts/python.exe" -m pip install --no-deps ruff==0.16.10
if ($LASTEXITCODE) { throw 'Ruff installation' }
Invoke-AcceptanceCheck "$lab/comparisons/quality.py" lint-tools/Scripts/ruff.exe baseline $product
```

[Campus](../comparisons/campus/check.py) и [маршруты](../comparisons/trails.py) проходят через общий механизм публикации. Подробный пример с двумя поставщиками можно повторить вручную [по шагам](../new-type.md). [Проверка инструкции](../comparisons/onboarding.py) обращается к установленной программе извне проекта, в том числе из путей с пробелами и кириллицей. Проверяются команды, результат компиляции, ссылки, повторный запуск и сохранность ранее созданных выходных файлов. [Контроль Python](../comparisons/quality.py) сравнивает одни и те же правила для 0011 и проверенной версии. Автоматического исправления исходников нет.

## 5. Повторить измерения по очереди

Для сравнения с 0011 используйте отдельное тихое окно и свежие каталоги. Эта часть повторяет `bench` и `large` из основной серии. При подготовке опубликованных данных основную серию разделили на группы, чтобы эти два задания попали на вторую позицию из четырёх. На первом и последнем шаге действует историческая программа. Её журналы обрабатывает [отдельный сборщик](../initial/collect_quiet.py).

```powershell
Get-AcceptanceClone 'andromeda-db-research' 'reference' '3faa5d660f5d834c167ab37b48c7681482b4b2c4'
$oldLab = 'reference/db-v2/stage-05/05-01-academic-core/hardening-03'
foreach ($name in @('base1','main','repeat','base2')) {
    if ($name.StartsWith('base')) {
        Invoke-AcceptanceCheck "$oldLab/run.py" baseline "timing-$name" bench large
        Invoke-AcceptanceCheck "$lab/initial/collect_quiet.py" "timing-$name" |
            Set-Content -Encoding utf8 "$name.json"
    } else {
        Invoke-AcceptanceCheck "$lab/run.py" $product "timing-$name" bench large
        Invoke-AcceptanceCheck "$lab/collect.py" "timing-$name" "reduced-$name" bench large
    }
}
Get-AcceptanceClone 'andromeda' 'v13' '08ca682b0aa921f7231a44415d4ac391b0566833'
New-Item -ItemType Directory -Path measurements | Out-Null
foreach ($mode in @('dependencies','bounded','paired','lookups')) {
    Invoke-AcceptanceCheck "$lab/capacity.py" $product $mode "measurements/$mode-0017.json"
}
Invoke-AcceptanceCheck "$lab/capacity.py" v13 lookups measurements/lookups-0013.json
foreach ($mode in @('bounded','paired')) {
    Invoke-AcceptanceCheck "$lab/capacity.py" baseline $mode "measurements/$mode-0011.json"
}
Invoke-AcceptanceCheck "$lab/capacity.py" $product universities measurements/universities.json
foreach ($key in @('v12','product')) {
    Invoke-AcceptanceCheck "$lab/run.py" $key "quiet-$key" registry
    Invoke-AcceptanceCheck "$lab/collect.py" "quiet-$key" "verified-$key-quiet" registry
}
```

В [сводке сравнения](comparisons/balanced.json) есть `base1` и `base2`, а также квитанция и измерения `repeat`. Измерения `main` находятся в [benchmark.json](results/benchmark.json) и [large.json](results/large.json). Все четыре результата должны иметь одинаковый отпечаток содержимого и одинаковое число проверенных строк в каждом выпуске. Для [сводки по реестру](comparisons/registry-alone.json) сохранены по три файла `run`, `checks` и `registry` для 0012 и 0017. Контроль с параллельно выполнявшимися заданиями хранится [отдельно](comparisons/registry-0012/registry.json).

[Программа нагрузочных испытаний](../capacity.py) отклоняет запуск с подключением к внешней базе и файл результата, который уже существует. В `dependencies` сравнение проводится на тех же данных в одной базе. Проверяются идентичность ссылок и порядок выдачи. В `universities` сверка выполняется для каждой организации, в том числе ранее загруженных. [Результаты и ограничения измерений](performance.md) включают стоимость записи и повторных проверок.
