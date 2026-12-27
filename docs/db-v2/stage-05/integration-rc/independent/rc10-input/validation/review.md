# Проверка счётчиков публикации

Product 1b4275be1fd823471767a46f5cd928d724f50edd, миграция 0035, отдельный кластер PostgreSQL 16 из tests/conftest.py:35–62, синтетические данные remediation_helpers.add_full_dataset(with_second_unit=True). Пути в Product указаны от backend/db_v2.

В Research docs/db-v2/stage-03/logical-attributes.csv:868 требуется число проверенных обязательных компонентов. В andromeda_db2/sql/0017_validation.sql:75,127,148 считались строки с required. По andromeda_db2/sql/0010_manifest.sql:130–135 проверка ищет вид компонента среди всех строк. Политика academic-core-05.1 версии 1 содержит 15 видов (0005_publication.sql:38–46).

| Случай | Старый счётчик | Проверено | Присутствует | Исход |
|---|---:|---:|---:|---|
| Две строки org_unit | 2 | 15 | 1 | failed, 14 отсутствуют |
| Без org_unit | 15 | 15 | 14 | failed, 1 отсутствует |
| Пустой | 0 | 0 | null | failed, manifest_empty |
| Полный | 17 | 15 | 15 | passed |
| Архивная политика | не замерялся | 0 | null | failed, policy_missing_or_inactive |

При досрочном возврате (0010_manifest.sql:21–34) покрытие неизвестно. Для отсутствующей политики validate_release отклоняет запрос до создания записи. В новых проверках required_component_count и checked_count считают проверенные типы. policy_count содержит число разных требуемых типов. present_count получен из ошибок manifest_incomplete того же снимка. count и required_entry_count содержат прежнее число обязательных строк. Старые записи сохраняют прежнюю семантику и не содержат checked_count.

Воспроизведение из backend/db_v2 с ANDROMEDA_DB2_PG_BIN для PostgreSQL 16 и ANDROMEDA_DB2_TMP для нового временного каталога

    ../.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q --tb=short tests/test_validation_counts.py
    ../.venv/Scripts/ruff.exe check --no-cache tests/test_validation_counts.py
    ../.venv/Scripts/ruff.exe format --no-cache --check tests/test_validation_counts.py

До исправления базовые наблюдения в base.log, новый тест на 0035 падает с KeyError policy_count (red.log). Временный вариант upgrade.py выполнил 0036_validation.sql в фикстуре после записи успешного выпуска от 0035 под ролью владельца. Проверены равенство всей исторической записи, владелец и ACL функции, прежний результат при повторе, valid и receipt_snapshot_verified. Все пять новых сценариев проверили повтор ответа, отсутствие дублей и соответствие ошибок. green.log — 1 passed in 20.72s. Оба запуска Ruff успешны. Постоянный тест ожидает подключение SQL к Alembic. Переходы от 0023 и 0024 и совместный прогон с остальными изменениями 0036 в этот замер не входят.
