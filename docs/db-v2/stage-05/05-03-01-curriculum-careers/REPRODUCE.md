# Воспроизведение

Исходный Product берётся из ветки codex/stage-05-2-final по SHA 2ce3966f9b9c5c44b888082d667a570022b84d96. База Research — SHA b3d3d315106be0d56bc7cfaf69880914f143358a, рабочая ветка — codex/stage-05-3-1-curriculum-careers. Заморозка перед открытием контрольных документов — dec2e92e754961ad223ac2606e04aeadc00ad6b5. Дельта переноса — d8feb7f34c63a53ec3a7a431d4b7a8f7f4682b90.

~~~powershell
git -c core.autocrlf=false clone -b codex/stage-05-2-final https://github.com/artemnoor/andromeda.git product
git -c core.autocrlf=false clone -b codex/stage-05-3-1-curriculum-careers https://github.com/artemnoor/andromeda-db-research.git research
$product = (Resolve-Path product).Path
$snapshots = Join-Path (Get-Location) 'private-snapshots'
$out = Join-Path (Get-Location) 'stage-0531-output'
python -m venv lab-env
$py = (Resolve-Path lab-env/Scripts/python.exe).Path
& $py -m pip install "$product/backend/db_v2" 'pytest==9.2.0' 'requests==2.34.2' 'openpyxl==3.1.5' 'PyMuPDF==1.25.1'
Set-Location research/docs/db-v2/stage-05/05-03-01-curriculum-careers
$env:PYTHONUTF8='1'
& $py lab.py --raw $snapshots --control --fetch --output "$out-corpus.json"
& $py -m pytest -q -p no:cacheprovider
& $py historical.py $product "$out-historical.json"
& $py verify.py --raw $snapshots --out $out
& $py fresh_check.py --fetch --raw $snapshots --out "$out-fresh-check.json"
& $py lab.py --raw $snapshots --control --plan nn-pip-plan-2025 bm-pe-plan-2026 rudn-pi-plan-2025 --role programmer --output "$out-role.json"
& $py lab.py --raw $snapshots --plan nn-pip-plan-2025 --program nn-pip --cohort 2025 --output "$out-pip.json"
$env:ANDROMEDA_DB2_PG_BIN = 'C:/path/to/postgresql-16.12/bin'
& $py sdk_lab.py --raw $snapshots --product $product --control --out "$out-sdk.json"
~~~

Бинарные снимки держите вне git. Имена определяются data/sources.json, data/additional-sources.json, data/control-sources.json и data/extra-check-source.json. Получение проверяет SHA исходных байтов. Вариант после изменения с тем же URL регистрируется отдельно. Для отказов издателя сохранены HTTP-статусы и пробелы. После заполнения локального кэша опустите fetch. Тесты модели, анализ исторических git-объектов и сверка сохранённых артефактов идут без сети. С локальным кэшем воспроизводятся и разбор реальных файлов, карьерные запросы и сквозной PostgreSQL. Установка зависимостей без сети требует заранее сохранённых wheel.

Историческая проверка читает git-объекты Product 70d780f3d0c59f3ca2b6b8428136d039af93cfd7, доступные в полном клоне. Она пересчитывает контроль трёх планов из bundle и сверяет 113 + 84 + 131, семестры и отсутствующие значения со Stage 04.3. Она не требует старых рабочих БД или дампов. [Контроль](evidence/historical.json)

Стенд запускает временный PostgreSQL 16.12 на loopback с произвольным свободным портом и проверяет 160012 и миграцию 0023_adm_disclosure. Для стенда использована Windows 10, Python 3.11, Ryzen 5 5600X (6 ядер, 12 потоков) и 16 ГиБ ОЗУ. Сценарий ставит контракт под ролью owner, импортирует через importer/editor, принимает решение через reviewer и читает через reader. Он останавливает временный кластер в конце. UUID квитанций, манифесты с UUID и времена оплатформенного прогона могут различаться. Фиксированный критерий чистого повтора — байты audit.json и семантические SHA каждого выпуска, а также одинаковые решения сценариев и неизменность старого выпуска внутри запуска.

SDK отдельно собирается из чистого Product и сравнивается с wheel принятой Research. В исследованном наборе 167 из 169 распакованных файлов совпали побайтно. Разошлись метаданные сборщика WHEEL и производный RECORD. Хеши самих архивов различаются. [Стенд](sdk_lab.py) · [Чистый повтор](evidence/reproduction.json)

## Команды для исправленной версии

Используйте [чистый повтор Stage 05.3.1-R](remediation/REPRODUCE.md) для исследовательского коммита c90e2b1. Выше сохранена процедура исходного эксперимента.
