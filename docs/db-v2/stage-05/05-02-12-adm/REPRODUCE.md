# Воспроизведение Stage 05.2.12

Нужны Windows, PowerShell, Python 3.11, PostgreSQL 16.12 и чистые клоны Product и Research. Для двух исторических интеграций нужны локальный Docker с `postgres:16.12` и копии продукта на `e436fbbfe73434d4b07b6c9a3fbc1d198abf7036` и `d44e99cfb03c4ede425a62b6b58b6817c1970bb4`. Проверки создают временные кластеры и локальные синтетические SQLite-очереди.

~~~powershell
$env:PYTHONUTF8 = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:ANDROMEDA_DB2_PG_BIN = 'D:/adm5211-pg16/pgsql/bin'
$env:ANDROMEDA_DB2_TMP = 'D:/adm5212-lab/replay'
$db2 = 'D:/stage-05212-product/backend/db_v2'
$stage = 'D:/stage-05212-research/docs/db-v2/stage-05'
$accept = "$stage/05-02-12-adm"
$contract = "$stage/05-02-02-adm"

Set-Location $db2
python -B -m pytest -q -p no:cacheprovider
python -B -m pytest --collect-only -q -p no:cacheprovider
python -B -m pytest -q -p no:cacheprovider "$contract/test_contract.py" "$contract/test_remediation.py"

$env:PYTHONPATH = "$contract;$db2/tests;$db2"
Set-Location "$accept/probes/0511"
python -B -m pytest -q -p no:cacheprovider test_review.py
python -B cases.py
python -B check_races.py

Set-Location "$accept/probes/0512"
python -B -m pytest -q -p no:cacheprovider -s test_independent.py
python -B orders.py
python -B "$stage/05-02-11-adm/check_permutations.py"

Remove-Item Env:PYTHONPATH
python -B "$contract/integration.py" 'D:/stage-05212-sdk18'
python -B "$contract/integration.py" 'D:/stage-05212-sdk20'
~~~

Проверки PostgreSQL в чистой установке повторяют 11 узлов сценариев из 05.2.11 и две проверки строгой проекции. Скопируйте `tests` и `alembic.ini` в отдельную папку, замените в копии INI `script_location` на `andromeda_db2:migrations` и добавьте `test_postgres_projection.py` из каталога 05.2.11 в `tests`. Не копируйте пакет SDK из исходников.

~~~powershell
Set-Location $db2
python -m pip wheel --no-build-isolation --no-deps -w D:/stage-05212-dist .
python -m venv D:/stage-05212-venv
$py = 'D:/stage-05212-venv/Scripts/python.exe'
& $py -m pip install 'D:/stage-05212-dist/andromeda_db2-0.3.0.dev9-py3-none-any.whl' 'pytest==8.3.4'
$runner = 'D:/stage-05212-wheel-tests'
New-Item -ItemType Directory -Path $runner
Copy-Item -LiteralPath 'tests','alembic.ini' -Destination $runner -Recurse
Copy-Item -LiteralPath "$stage/05-02-11-adm/test_postgres_projection.py" -Destination "$runner/tests"
$ini = "$runner/alembic.ini"
[IO.File]::WriteAllText($ini, [IO.File]::ReadAllText($ini).Replace(
  'script_location = %(here)s/andromeda_db2/migrations', 'script_location = andromeda_db2:migrations'
))

Set-Location $runner
& $py -I -c 'import andromeda_db2; print(andromeda_db2.__file__, andromeda_db2.__version__)'
& $py -B -m pytest -q -p no:cacheprovider tests/test_transport_config.py tests/test_adm_0023.py tests/test_adm.py::test_lifecycle tests/test_postgres_projection.py tests/test_adm_delivery.py

$env:PYTHONPATH = "$contract;$runner/tests"
Set-Location "$accept/probes/0511"
& $py -B cases.py
& $py -B -m pytest -q -p no:cacheprovider test_review.py
Set-Location "$accept/probes/0512"
& $py -B -m pytest -q -p no:cacheprovider -s test_independent.py
& $py -B orders.py
& $py -B "$stage/05-02-11-adm/check_permutations.py"
~~~

В новом временном каталоге `upgrade.py create-dev7` и `upgrade.py create-dev8` запускаются с соответствующими установленными wheel предыдущих этапов и `PYTHONPATH` к тестовым фикстурам. В том же каталоге `upgrade.py verify-dev9` запускается с текущим SDK. [Скрипт миграции](upgrade.py)

Для сравнения стоимости запустите `benchmark.py` с импортом SDK и тестовых фикстур соответствующего ревизии продукта. Скрипт создаёт одинаковую синтетическую историю из 100, 1 000 и 5 000 принятых записей. Измеряется продвижение одного пакета в SQLite после копирования подготовленной базы. Приводятся девять измерений и медиана для каждого размера. [Скрипт измерения](benchmark.py)

## Публикация

Ветку каждого репозитория можно клонировать командой `git clone --branch codex/stage-05-2-12-adm --single-branch <url> <каталог>`. Для Windows используйте `-c core.autocrlf=false`, чтобы проверить закреплённые байты CSV и SQL. Команда `python -B verify.py <каталог Product>` из папки отчёта сверяет коммит, дерево, wheel, журналы и восстановленные исходные файлы.

Локальный исходный снимок Research `d416ecfdad1794efba7efd88b261939664e9a1bd` остаётся источником оригинальных доказательств Stage 05.2.11. В публичной копии сохранены все предшествующие продуктовые изменения и проверочные данные. Три старых файла с путями домашнего каталога исключены только из публичной проекции. Это `05-02-11-adm/evidence/baseline-import.txt`, `baseline-pins.txt` и `baseline-wheel-import.txt`. Контрольные суммы исходного протокола сохранены. [Результаты для исходников и wheel](verification.json)
