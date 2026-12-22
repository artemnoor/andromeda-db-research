# Stage 05.3.2 · Реализация и проверка

[Матрица до реализации](implementation/MATRIX.md) сохраняет исходные требования. [Первый лабораторный срез](README.md) и [приёмка 05.3.1-R](../05-03-01-curriculum-careers/remediation/REPORT.md) остаются отдельными входами.

## Развёртывание

Нужны чистые клоны Product и Research на ветке `codex/stage-05-3-2-implementation`, Python 3.11+ и отдельные бинарники PostgreSQL 16.12. Путь к PostgreSQL задаётся `ANDROMEDA_DB2_PG_BIN`. Не используйте постоянный DSN. Скрипт продуктовой проверки создаёт одноразовый кластер, отдельные роли и тестовые записи Academic.

```powershell
python -m venv $envDir
$py = Join-Path $envDir Scripts/python.exe
& $py -m pip wheel --no-deps --wheel-dir $wheelDir "$product/backend/db_v2"
$wheel = Get-ChildItem "$wheelDir/andromeda_db2-0.3.0.dev11-*.whl"
Get-FileHash $wheel.FullName -Algorithm SHA256
& $py -m pip install $wheel.FullName "requests==2.34.2" "openpyxl==3.1.5" "PyMuPDF==1.25.1" "pytest==9.2.0"
```

Переменные `$raw` и `$holdout` указывают на снимки, перечисленные в [реестрах и инструкции 05.3.1-R](../05-03-01-curriculum-careers/remediation/REPRODUCE.md). Для ДГТУ применяется отдельный зарегистрированный вход в `dstu_format_probe.py`. Исполняемые файлы берутся из чистого клона.

```powershell
$stage = "$research/docs/db-v2/stage-05"
$lab = "$stage/05-03-01-curriculum-careers"
$ops = "$stage/05-03-02-career-operations"
$env:PYTHONUTF8 = "1"
$env:CURRICULUM_RAW = $raw
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
& $py -m pytest -q -p no:cacheprovider $lab --junitxml="$out/research.xml"
& $py -O "$lab/verify.py" --raw $raw --out "$out/corpus"
& $py -O "$lab/impact.py" --raw $raw --new-raw $holdout --out "$out/impact-current.json"
& $py -O "$lab/product_validation.py" --product $product --raw $raw --new-raw $holdout --stress --format-probe $dstu --out "$out/product-corpus.json"
& $py "$ops/run_product_suite.py" --db2 "$product/backend/db_v2" --identities "$lab/remediation/results/test-identities.json" --out "$out/product-tests"
& $py -O "$ops/dstu_format_probe.py" $dstu "$out/dstu-format.json"
& $py -O "$lab/classification_acceptance.py" --product $product --out "$out/classification.json"
& $py -O "$lab/product_projection_acceptance.py" --product $product --raw $raw --out "$out/projection.json"
```

Продуктовый скрипт собирает результаты в JSON, сверяет контрольные ответы через SDK и CLI. Допустимо ограничить диагностический запуск ключом `--organization`. Итоговый прогон использует все зарегистрированные вузы. ИТМО сохраняется как публичная схема без подтверждённого набора. Продуктовый скрипт регистрирует байты схемы как источник; прежняя лабораторная сверка исследует поля XLSX отдельно.

## Подключение формата

Адаптер передаёт точную опубликованную редакцию, наблюдения, координаты, семестры, типы величин и прямые связи пакетов. Общая логика принимает список нормализованных редакций. Актор связывает каждую редакцию с версией Academic. Редакционные и карьерные решения отдельны от разбора документа. Пример рабочего адаптера находится в [product_adapter.py](../05-03-01-curriculum-careers/product_adapter.py). Подробности схемы и CLI лежат в Product в `backend/db_v2/CURRICULUM.ru.md`.

Контроль нового формата сверяет два повторённых элемента плана ДГТУ, распределённого по парным страницам. Текстовый слой даёт разные коды. Проба сохраняет локаторы обоих наблюдений. Адаптер передаёт документ в карантин SDK, сохраняя исходную квитанцию при повторе. Инженерный проход по двум строкам занял 28 секунд, включая написание пробы и запуск. Машинная проверка заняла 341 мс. Это измерение частичной адаптации. Полная постановка ДГТУ на учёт потребует покрытия остальных строк, семестров и правил выбора. [Машинный результат](implementation/dstu-format.json)

## Граница подтверждений

Синтетическое межгрупповое правило применяется к структуре реального плана ННГУ. Источник запрета, соседнее разрешение и его отзыв должны воспроизводиться отдельными редакционными событиями. В просмотренном плане отдельное правило между группами не найдено.

Q-078 сохраняется отдельно. Реальный корпус доказывает наблюдаемое учебное содержание и частичное соответствие отдельных результатов профессиональным требованиям. Данные об освоении навыка конкретным человеком и фактических карьерных переходах отсутствуют.
