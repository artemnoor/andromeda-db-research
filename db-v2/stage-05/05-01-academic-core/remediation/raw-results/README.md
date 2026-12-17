# raw-results — санитизированные результаты

Локальные абсолютные пути, имена пользователей, пароли и секреты удалены. Все запуски
выполнены на одноразовом локальном PostgreSQL 16.12 (`server_version_num=160012`) и
синтетических fixtures / одобренном публичном bundle МГТУ; production не использовался.

| Файл | Содержание |
| --- | --- |
| `baseline-product25.txt` | Baseline 25 исходных product тестов на `8d1da8f…`: 25 passed (126.91 s) |
| `baseline-audit17.txt` | Baseline 17 независимых audit тестов на `8d1da8f…`: 17 passed (86.25 s) |
| `final-product43.txt` | Итоговый fresh-clone прогон `91ea1b6…`: 43 passed (377.85 s) |
| `audit17-on-remediation.md` | Исторический audit suite на remediation: 1 passed / 16 failed, таблица причин (ожидаемо) |
| `migration-upgrade-test.txt` | Отдельный прогон upgrade-теста 0005→0006 (12.27 s) |
| `benchmark-f14.json` | Метрики F-14: 1479/3479/10479 entries, timings, statuses |
| `import-migration-evidence.json` | Реальный импорт (counts/provenance/digest/roundtrip) и upgrade-report/triggers/schema inventory |

Структурированные сводки и SHA — в `../evidence/`.
