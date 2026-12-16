# Воспроизведение Stage 04

## Stage 04.3

Подготовьте PostgreSQL 16.12, Python и источники по Stage 04.2 ниже. Для основного прогона нужны ANDROMEDA_PRODUCT_ROOT, ANDROMEDA_OFFICIAL_042, ANDROMEDA_UNIVERSITY_DOCS, PG_BIN и ANDROMEDA_STAGE04_TMP. Для независимого синтетического прогона достаточно PG_BIN и ANDROMEDA_STAGE04_TMP.

    python db-v2/stage-04/validation/preflight.py --verify
    python db-v2/stage-04/tests/core043.py
    python db-v2/stage-04/tests/independent043.py
    python db-v2/stage-04/tests/recovery043.py
    python db-v2/stage-04/validation/readiness043.py

Команды запускают отдельные базы и перезаписывают только журналы прогона в рабочей копии. Для исходных контрпримеров сохранены журналы до исправлений. Длинные нагрузочные окна проверяются по опубликованным журналам предыдущего этапа.

## Stage 04.2

Соберите пакет в свежем checkout и проверьте его контрольные суммы до запуска. Дополнительно установите `beautifulsoup4==4.14.3`. Используйте версию продукта `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`. Сохраните во внешний каталог четыре ответа источников под указанными именами. У двух PDF адаптер сверяет SHA с закреплённым корпусом. Текущие HTML и JSON могут ротироваться; несовпадение или изменение заявленного тарифа требуется зафиксировать отдельно.

```powershell
$env:ANDROMEDA_OFFICIAL_042 = (Resolve-Path official042).Path
curl.exe --fail --location https://api.www.bmstu.ru/file/124757/download -o "$env:ANDROMEDA_OFFICIAL_042/pools.pdf"
curl.exe --fail --location https://api.www.bmstu.ru/file/123748/download -o "$env:ANDROMEDA_OFFICIAL_042/exams.pdf"
curl.exe --fail --location https://isot.bmstu.ru/edu/cost -o "$env:ANDROMEDA_OFFICIAL_042/tuition.html"
curl.exe --fail --location https://api.www.bmstu.ru/majors/prikladnaa-matematika-i-informatika-010302 -o "$env:ANDROMEDA_OFFICIAL_042/program.json"

python db-v2/stage-04/validation/preflight.py --verify
python db-v2/stage-04/tests/integrated042.py
python db-v2/stage-04/tests/domain042.py
python db-v2/stage-04/tests/contract042.py
python db-v2/stage-04/tests/proofs042.py
python db-v2/stage-04/tests/residual042.py
python db-v2/stage-04/tests/http_delivery042.py
python db-v2/stage-04/tests/independent042.py
python db-v2/stage-04/tests/recovery042.py
python db-v2/stage-04/validation/readiness042.py
```

Переменные для продукта, PostgreSQL и временного каталога описаны ниже. Пересозданные замеры изменяют рабочую копию свежего checkout. Для 100 вузов и 500 операций/с полное одиночное окно запускается отдельно командой `python db-v2/stage-04/benchmarks/pilot.py --stage042-high-rate`. Проверка контрольных сумм только валидирует опубликованные логи этого окна.

Требуются Git, Python 3.11, PostgreSQL 16.12 и свободное место во временном каталоге для двух копий маленького кластера. В Windows для PITR доступность `py -3` проверяется отдельно. Установите зависимости в отдельной среде.

```powershell
python -m pip install pytest==8.3.4 hypothesis==6.125.1 jsonschema==4.25.1 openpyxl==3.1.5 PyMuPDF==1.25.1 'psycopg[binary]==3.3.4' psutil==7.2.2
git clone --branch db-v2/stage-04-experimental-validation https://github.com/artemnoor/andromeda-db-research.git research
git clone --branch v1.0.1 --depth 1 https://github.com/artemnoor/andromeda.git product-v101
$env:ANDROMEDA_PRODUCT_ROOT = (Resolve-Path product-v101).Path
$env:ANDROMEDA_UNIVERSITY_DOCS = (Resolve-Path university-docs).Path
$env:PG_BIN = '<postgresql-16.12-bin>'
$env:ANDROMEDA_STAGE04_TMP = '<ASCII-scratch>'
$env:ANDROMEDA_STAGE03_PG_TMP = $env:ANDROMEDA_STAGE04_TMP
$env:PYTHONUTF8 = '1'
cd research
python db-v2/stage-04/validation/preflight.py --verify
python db-v2/stage-04/validation/baseline.py
python db-v2/stage-04/tests/auditor.py
python db-v2/stage-04/tests/mutations.py
python db-v2/stage-04/validation/contract_checks.py
python db-v2/stage-04/validation/lab.py
python db-v2/stage-04/adapters/bmstu.py
python db-v2/stage-04/adapters/bmstu041.py
python db-v2/stage-04/adapters/universities.py
python db-v2/stage-04/adapters/universities041.py
python db-v2/stage-04/adapters/taxonomy.py
python db-v2/stage-04/tests/transactions.py
python db-v2/stage-04/tests/extensions.py
python db-v2/stage-04/tests/runtime041.py
python db-v2/stage-04/tests/academic041.py
python db-v2/stage-04/benchmarks/derived.py
python db-v2/stage-04/validation/recovery.py
python db-v2/stage-04/tests/recovery041.py
python db-v2/stage-04/benchmarks/pilot.py
python db-v2/stage-04/validation/traceability.py
```

При первом шаге подготовьте внешний каталог university-docs. ИТМО и УрФУ берутся по EV-028/EV-029 из [реестра Stage 02](../stage-02/evidence-register.csv). Имена `itmo_ai360_plan.xlsx`, `urfu_biology_plan_00113713.pdf`, `etu_program.json` и `etu_tuition.pdf` ожидает адаптер. Ссылки ЛЭТИ и полученные SHA в [университетских доказательствах](raw-results/universities.json). Текущий экспорт ИТМО приводит к одному воспроизводимому падению хеш-проверки. Для точных 334/334 нужен архивный XLSX с прежним хешем, указанным в реестре. Дополнительная проверка текущего экспорта проверяет содержимое, сохраняя различие файлов.

Каждый запуск с PostgreSQL создаёт новый временный кластер. Нормальное завершение останавливает его и убирает каталог. По умолчанию тесты не принимают произвольный DSN. Результаты записываются поверх файлов собственного тестового checkout, поэтому целостность опубликованного пакета проверяется до повторного запуска. PG16.12 можно запустить на Windows нативно, Docker не требуется.

Для длинного диагностического окна запустите `python db-v2/stage-04/benchmarks/pilot.py --full-window`. Один такой запуск длится около 15 минут и не заменяет матрицу [протокола](experimental-protocol.md). `preflight.py --verify` проверяет опубликованные байты и ссылки, а не переисполняет окно.

Stage 04.1. `--stage041-size 100` и `--stage041-size 30` запускают по одному 600+300-секундному окну при 100 операций/с и 32 клиентах. `--stage041-paired` выполняет три коротких прогона на размер в чередующемся порядке. Короткие окна не засчитываются как S15. Сэмплер сохраняет нагрузку хоста, суммарную RSS процессов, IO, размеры индексов, WAL, типы ожидания активных сессий и семантический оракул.

Короткий ступенчатый профиль S16 воспроизводится `python db-v2/stage-04/benchmarks/stress041.py`. Эффекты сверяются после каждого окна.

Для E5 укажите `ANDROMEDA_E5_LOCAL` на локальный каталог модели `intfloat/multilingual-e5-small` ревизии `614241f622f53c4eeff9890bdc4f31cfecc418b3`, включите `HF_HUB_OFFLINE=1` и запустите `python db-v2/stage-04/tests/search041.py`. Скрипт использует локальные `transformers` и `torch`, проверяет SHA по [исходному манифесту](../../stage-07/input/multilingual-e5-small.json) и не использует удалённый сервис inference.
