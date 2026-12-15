# Негативные тесты verify_artifacts.py

Сценариев: 18; пройдено: 18/18. Каждый сценарий намеренно повреждает отдельную копию `db-v2/` и проверяет, что верификатор возвращает ненулевой код и ожидаемый код ошибки.

| Тест | Повреждение | Ожидаемый код | Exit | Коды в отчёте | Результат |
| --- | --- | --- | --- | --- | --- |
| CTRL-POS | clean copy passes verifier | `NO_ERRORS` | 0 |  | **PASS** |
| N01 | deleted required file | `MISSING_ARTIFACT` | 1 | BROKEN_LINK, CHECKSUM_MISMATCH, CSV_SCHEMA, MISSING_ARTIFACT | **PASS** |
| N02 | invalid JSON format | `CSV_SCHEMA` | 1 | CHECKSUM_MISMATCH, CSV_SCHEMA, REVISION_MISMATCH | **PASS** |
| N03 | missing required field/column | `CSV_SCHEMA` | 1 | CHECKSUM_MISMATCH, CSV_SCHEMA | **PASS** |
| N04 | empty ID | `EMPTY_ID` | 1 | CHECKSUM_MISMATCH, EMPTY_ID | **PASS** |
| N05 | duplicate ID | `DUPLICATE_ID` | 1 | CHECKSUM_MISMATCH, CSV_SCHEMA, DUPLICATE_ID | **PASS** |
| N06 | broken relative link | `BROKEN_LINK` | 1 | BROKEN_LINK, CHECKSUM_MISMATCH | **PASS** |
| N07 | wrong table name / unknown FK target | `UNKNOWN_TABLE` | 1 | CHECKSUM_MISMATCH, UNKNOWN_TABLE | **PASS** |
| N08 | nonexistent function/symbol in source locator | `SOURCE_SYMBOL_MISSING` | 1 | CHECKSUM_MISMATCH, SOURCE_SYMBOL_MISSING | **PASS** |
| N09 | wrong percentage in quantitative claim | `CLAIM_MISMATCH` | 1 | CHECKSUM_MISMATCH, CLAIM_MISMATCH | **PASS** |
| N10 | substituted SQL result row | `SQL_RESULT_MISMATCH` | 1 | CHECKSUM_MISMATCH, SQL_RESULT_MISMATCH | **PASS** |
| N11 | wrong schema revision | `REVISION_MISMATCH` | 1 | CHECKSUM_MISMATCH, REVISION_MISMATCH | **PASS** |
| N12 | corrupted Mermaid ER diagram | `MERMAID_SYNTAX` | 1 | CHECKSUM_MISMATCH, MERMAID_SYNTAX | **PASS** |
| N13 | wrong checksum in manifest | `CHECKSUM_MISMATCH` | 1 | CHECKSUM_MISMATCH | **PASS** |
| N14 | local path / sensitive literal | `SENSITIVE_LITERAL` | 1 | CHECKSUM_MISMATCH, SENSITIVE_LITERAL | **PASS** |
| N15 | GitHub token pattern | `SECRET` | 1 | CHECKSUM_MISMATCH, SECRET | **PASS** |
| N16 | binary/dump file included | `BINARY_FILE` | 1 | BINARY_FILE, CHECKSUM_MISMATCH | **PASS** |
| N17 | unconfirmed critical P0 claim | `UNCONFIRMED_P0` | 1 | CHECKSUM_MISMATCH, UNCONFIRMED_P0 | **PASS** |

Примечание: после первого изменения любой файл также может вызывать CHECKSUM_MISMATCH — это ожидаемо; тест требует наличия специфического кода для своего типа повреждения. Позитивный контроль CTRL-POS проверяет чистую копию (exit 0).
