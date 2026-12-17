# evidence — структурированные доказательства

| Файл | Содержание |
| --- | --- |
| `product-commit.json` | SHA/ветки/базы product, research и audit; pinned source; migration head; число тестов |
| `fresh-clone-verification.json` | Проверка свежего клона product `91ea1b6…`: 43 passed, 0 failed/skipped, 377.85 s, чистое дерево |
| `schema-inventory.json` | Инвентарь схемы после 0006 (79 таблиц, 1 view, 170 функций, 135 индексов, 189 CHECK, 27 UNIQUE, 216 FK); новые колонки и индексы |
| `test-coverage-map.json` | Карта 26 находок → regression tests / документы, перечень новых тестов |

Все данные получены из локальных одноразовых PostgreSQL 16.12 прогонов и санитизированы;
машинно-читаемые JSON проверены на валидность.
