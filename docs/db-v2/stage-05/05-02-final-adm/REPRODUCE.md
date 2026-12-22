# Воспроизведение финальной приёмки ADM

В обоих репозиториях используется ветка `codex/stage-05-2-final`. Для проверки закреплённых байтов на Windows клонируйте с `-c core.autocrlf=false`. Нужны Python 3.11, тестовые зависимости Product и PostgreSQL 16.12. Тестовая инфраструктура создаёт временные кластеры и локальные синтетические SQLite-очереди. Адрес рабочей БД не нужен.

~~~powershell
$env:PYTHONUTF8 = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:ANDROMEDA_DB2_PG_BIN = 'D:/pg16/bin'
$env:ANDROMEDA_DB2_TMP = 'D:/adm-replay-lab'
$db2 = 'D:/product/backend/db_v2'
$stage = 'D:/research/docs/db-v2/stage-05'
$accept = "$stage/05-02-final-adm"
$contract = "$stage/05-02-02-adm"
$prior = "$stage/05-02-12-adm"

Set-Location $db2
python -B -m pytest --collect-only -q -p no:cacheprovider
python -B -m pytest -q -p no:cacheprovider

Set-Location $stage
python -B -m pytest -q -p no:cacheprovider "$contract/test_contract.py" "$contract/test_remediation.py"

$env:PYTHONPATH = "$contract;$db2/tests;$db2"
Set-Location "$prior/probes/0511"
python -B -m pytest -q -p no:cacheprovider test_review.py
python -B cases.py
python -B check_races.py

Set-Location "$prior/probes/0512"
python -B -m pytest -q -p no:cacheprovider test_independent.py
python -B orders.py
python -B "$stage/05-02-11-adm/check_permutations.py"

Set-Location "$accept/probes"
python -B -m pytest -q -p no:cacheprovider test_boundary.py
python -B test_graphs_standalone.py
~~~

Исторические интеграции запускаются без `PYTHONPATH` командой `python -B "$contract/integration.py" <каталог исторического Product>`. Нужны чистые копии на `e436fbbfe73434d4b07b6c9a3fbc1d198abf7036` и `d44e99cfb03c4ede425a62b6b58b6817c1970bb4` и локальный Docker с `postgres:16.12`.

Для пакетной проверки соберите `python -m pip wheel --no-build-isolation --no-deps -w <каталог wheel> .` из Product `backend/db_v2` и установите wheel с pytest в чистый venv. Скопируйте `tests` и `alembic.ini` в отдельную папку, замените в копии INI `script_location` на `andromeda_db2:migrations` и добавьте `test_postgres_projection.py` из этапа 05.2.11 в `tests`. Проверьте путь импорта с `python -I -c "import andromeda_db2; print(andromeda_db2.__file__)"`. Выполните пакетные тесты из отдельной папки, без пути к исходникам Product. Повторите независимые сценарии, графы и перестановки с установленным SDK. При запуске проб укажите в `PYTHONPATH` только каталог контракта Research и копию тестовых фикстур.

~~~powershell
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
Set-Location $db2
python -m pip wheel --no-build-isolation --no-deps -w D:/adm-final-dist .
python -m venv D:/adm-final-venv
$pythonVenv = 'D:/adm-final-venv/Scripts/python.exe'
& $pythonVenv -m pip install 'D:/adm-final-dist/andromeda_db2-0.3.0.dev10-py3-none-any.whl' 'pytest==8.3.4'
$runner = 'D:/adm-final-wheel-tests'
New-Item -ItemType Directory -Path $runner
Copy-Item -LiteralPath 'tests','alembic.ini' -Destination $runner -Recurse
Copy-Item -LiteralPath "$stage/05-02-11-adm/test_postgres_projection.py" -Destination "$runner/tests"
$ini = "$runner/alembic.ini"
[IO.File]::WriteAllText($ini, [IO.File]::ReadAllText($ini).Replace(
  'script_location = %(here)s/andromeda_db2/migrations', 'script_location = andromeda_db2:migrations'
))
Set-Location $runner
& $pythonVenv -I -c 'import andromeda_db2; print(andromeda_db2.__file__, andromeda_db2.__version__)'
& $pythonVenv -B -m pytest -q -p no:cacheprovider tests/test_transport_config.py tests/test_adm_0023.py tests/test_adm.py::test_lifecycle tests/test_postgres_projection.py tests/test_adm_delivery.py
$env:PYTHONPATH = "$contract;$runner/tests"
Set-Location "$accept/probes"
& $pythonVenv -B -m pytest -q -p no:cacheprovider test_boundary.py
& $pythonVenv -B test_graphs_standalone.py
& $pythonVenv -B check_dag_requirements.py
~~~

В новом временном каталоге выполните `upgrade_final.py create-dev7`, `create-dev8` и `create-dev9` из окружений с соответствующими установленными wheel. В том же каталоге выполните `upgrade_final.py verify-dev10` из текущего окружения. Каждый вызов принимает имя фазы и временный каталог. В `PYTHONPATH` передайте каталог тестовых фикстур. [Проверка физических файлов](upgrade_final.py)

Исторические wheel находятся в каталогах [dev7](../05-02-09-adm/dist), [dev8](../05-02-11-adm/dist) и [dev9](../05-02-12-adm/dist). Установите каждый в отдельный venv.

Скрипт `benchmark.py` сравнивает одинаковые истории из 100, 1 000 и 5 000 событий. Укажите исходники и тестовые фикстуры версии в `PYTHONPATH`. Запустите сначала dev9, затем dev10 и повторите в обратном порядке. В каждом прогоне измеряются девять вызовов для каждого размера. Отдельно записываются длительность приёма, интервал от `BEGIN IMMEDIATE` до возврата из вызова и пустой идемпотентный повтор. [Методика](benchmark.py)

Для сверки частного архива независимой приёмки 05.2.12 укажите его локальный каталог в `python -B verify_prior_review.py <каталог архива>`. Скрипт проверяет все 39 оригиналов по опубликованному историческому реестру. В поставку добавлен исходный сценарий исторического обновления, а исходные журналы и рабочие файлы хранятся в архиве. [Проверка реестра](verify_prior_review.py)
