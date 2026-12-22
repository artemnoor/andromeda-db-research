# Повторение Stage 05.2.11

Нужны Windows, Python 3.11, PostgreSQL 16.12, PowerShell и локальный Docker для двух исторических SDK. Источник PostgreSQL на стенде — EDB 16.12 для Windows. Выделить отдельные каталоги данных и журналы. Папки `D:/adm5211-final-product` и `D:/adm5211-clean-research` использованы как отдельные чистые клоны, а `D:/db2ac513/review-adm-0522` как неизменяемый внешний набор проверок.

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:ANDROMEDA_DB2_PG_BIN = 'D:/adm5211-pg16/pgsql/bin'
$env:ANDROMEDA_DB2_TMP = 'D:/adm5211-lab/repeat'
$db2 = 'D:/adm5211-final-product/backend/db_v2'
$contract = 'D:/adm5211-clean-research/docs/db-v2/stage-05/05-02-02-adm'
$review = 'D:/db2ac513/review-adm-0522'

Set-Location $db2
python -B -m pytest -q -p no:cacheprovider
python -B -m pytest --collect-only -q -p no:cacheprovider
python -B -m pytest -q -p no:cacheprovider "$contract/test_contract.py" "$contract/test_remediation.py"

$env:PYTHONPATH = "$contract;$db2/tests;$db2"
Set-Location $review
python -B cases.py
python -B -m pytest -q -p no:cacheprovider test_review.py
python -B check_races.py

Remove-Item Env:PYTHONPATH
python -B "$contract/integration.py" 'D:/adm5211-sdk18'
python -B "$contract/integration.py" 'D:/adm5211-sdk20'
```

Первый запуск продукта выполнялся по четырём непересекающимся спискам модулей из [evidence](evidence). Набор ADM входит в полный результат. Для исторических SDK использованы чистые клоны на `e436fbbfe73434d4b07b6c9a3fbc1d198abf7036` и `d44e99cfb03c4ede425a62b6b58b6817c1970bb4`.

```powershell
Set-Location $db2
python -m pip wheel --no-build-isolation --no-deps -w D:/adm5211-out .
python -m venv D:/adm5211-verify-venv
$py = 'D:/adm5211-verify-venv/Scripts/python.exe'
& $py -m pip install 'D:/adm5211-out/andromeda_db2-0.3.0.dev8-py3-none-any.whl' 'pytest==8.3.4'
$runner = 'D:/adm5211-package-tests'
New-Item -ItemType Directory -Path $runner
Copy-Item -LiteralPath 'tests','alembic.ini' -Destination $runner -Recurse
$ini = "$runner/alembic.ini"
(Get-Content -Raw -LiteralPath $ini).Replace(
  'script_location = %(here)s/andromeda_db2/migrations',
  'script_location = andromeda_db2:migrations'
) | Set-Content -NoNewline -Encoding utf8 -LiteralPath $ini

Set-Location $runner
& $py -I -c 'import andromeda_db2; print(andromeda_db2.__file__, andromeda_db2.__version__)'
& $py -B -m pytest -q -p no:cacheprovider tests/test_transport_config.py tests/test_adm_0023.py tests/test_adm.py::test_lifecycle
& $py -B -m pytest -q -p no:cacheprovider tests/test_adm_delivery.py

$env:PYTHONPATH = $contract
Set-Location $review
& $py -B cases.py
& $py -B -m pytest -q -p no:cacheprovider test_review.py
```

Пакетный набор фиксирует шесть сценариев транспорта, четыре проверки раскрытия и конкурентного чтения 0023 и полный цикл ADM с публикацией. Сопоставление списков тестов, SHA и JUnit приведены в реестре. Старый журнал dev7 сохранил количество пакетных проверок без имён отдельных тестов.

Матрица перестановок запускается из исходников с `PYTHONPATH="$db2/tests;$db2"` и из чистого venv с `PYTHONPATH="$runner/tests"`. Команда `python -B check_permutations.py` из каталога отчёта проверяет 120 порядков отдельной цепи и 120 порядков групп с зависимым продолжением и независимым потоком.

Для дополнительной проверки продуктового аналога R5 скопируйте `test_postgres_projection.py` из каталога отчёта в `$runner/tests`. Запустите `& $py -B -m pytest -q -p no:cacheprovider tests/test_postgres_projection.py`. PostgreSQL сначала подтверждает исходный план, затем отклоняет тот же план при `true` вместо ID и `null` вместо основания.
