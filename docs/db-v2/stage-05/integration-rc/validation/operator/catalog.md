# Обновление действующего каталога DB 2.0

В рабочем дереве Product до исправления `andromeda-bmstu db2-catalog` отклонялся с кодом 2 на всех четырёх действиях. Исходная версия CLI — `850fee5c2838b75da6d468b89ff785e30c702fad`. В новой версии проверены справка установленной команды и отказ `credentials_required` без сеанса импортёра. Инструкция с входами и полномочиями находится в `backend/services/ingestion/README.md`.

Для отдельного каталога на DB 2.0 оператор работает с привязанными карточками одного вуза. `stage` возвращает исходную квитанцию, включая карантин. `diff` сверяет публичные поля и доступную версию плана. Статус `not_visible` не доказывает отсутствия карточки. `review` требует совпадения исходного дайджеста массива карточек и текущего выпуска. Две роли должны использовать одну физическую БД, но разные логины. `commit` требует UUID выпуска и команды. Путь не переносит старые предложения DB 1.0, не заменяет предварительную привязку исходных документов и не изменяет порядок допуска фиксированного пакета v1.

Из `backend` выполнены две серии проверок с точным обращением порядка через хук `pytest_collection_modifyitems` и `items.reverse()`. Успешны 64 из 64 в каждом порядке, без пропусков. Из них 28 новых юнит-тестов проверяют разбор, передачу полномочий, защиту ввода и вывода, прерывание при расхождении и порядок границ транзакций. В них заглушки SDK и соединений. Исполнение SQL, удержание реальных блокировок и изменение пользовательской выдачи требуют отдельного сквозного испытания. Локальный Ruff прошёл.

```powershell
python -B -m pytest -q -p no:cacheprovider --tb=short tests/test_db2_catalog_cli.py tests/test_ingestion_cli_db2.py tests/test_ingestion_cli_composition.py tests/test_import_boundaries.py tests/test_bmstu_ingestion.py::test_fixture_capture_and_parse_are_offline_and_reproducible tests/test_bmstu_ingestion.py::test_parser_rejects_fixture_bytes_that_do_not_match_manifest
python -B -m ruff check tests/test_db2_catalog_cli.py services/ingestion-cli
```

Контрольные суммы SHA-256 исходных текстов UTF-8 c LF в испытании разработки

- `backend/services/ingestion-cli/src/andromeda_ingestion_cli/cli.py` — `6226782869f77cc0f09407ad5d1ede44c1a041868e8d2e7197de167f3adecf93`
- `backend/services/ingestion-cli/src/andromeda_ingestion_cli/catalog_workflow.py` — `0fe63e04c25c096b7cad1a7de11504728f3248a8a3cf3aea38491b3d69d135c0`
- `backend/services/ingestion/README.md` — `93a9dbaf5e4d484f333d242f56be09c557ebd98a7b1f86468abcddc691b1366b`
- `backend/tests/test_db2_catalog_cli.py` — `98f16a6f5a2930660cb9ea954a0884190a5f1a0585ad86c0a02e6e1c2ad1b247`
