# Андромеда DB 2.0 · локальная поставка RC15

Стенд для разработки и проверки. Ветви `codex/db2-integration-rc` в [Product](https://github.com/artemnoor/andromeda/tree/codex/db2-integration-rc) и [Research](https://github.com/artemnoor/andromeda-db-research/tree/codex/db2-integration-rc). Product `63b74be465ee54713b29efa3b8408939df0889dd`, Research — коммит с этим документом и [контрактом RC15](release_contract.py). Перед установкой сохраните вывод `git rev-parse HEAD` в обоих клонах. Используйте [инструкцию запуска](https://github.com/artemnoor/andromeda/blob/63b74be465ee54713b29efa3b8408939df0889dd/backend/db_v2/INTEGRATION.ru.md). SDK `0.4.0rc15`, PostgreSQL 16.12, миграция `0042_result_seal`. SHA-256 wheel `ed5575ba12a61c9b6b1e7b79c50ed2bc45b568b6ff1d33a46926eff901b99889`.

[Исправления и результаты разработки](validation/RC15.md) · [Матрица A–H](acceptance.csv) · [Команды приёмки](README.md) · [Условия доступа к документам](data/README.md).

Этот срез фиксирует исполняемые входы для запуска из чистых клонов. Локальная поставка не имеет допуска к production. Длительные матрицы нагрузки и полная повторная приёмка всех модулей на RC15 исключены из заключительного запуска по решению завершить эксперимент после локальной демонстрации. Результаты предыдущих версий учитываются отдельно.
