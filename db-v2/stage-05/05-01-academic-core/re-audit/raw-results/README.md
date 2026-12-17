# Raw results — Stage 05.1.1 independent re-audit

Все журналы получены в изолированном локальном PostgreSQL 16.12 (`server_version_num=160012`) на product `91ea1b6bb0a4df5ab4060fc0755f631302c85037` и research base `69530c7ea92b43dd23d1712ee0dcd809e3e03231`. Локальные пользовательские пути заменены плейсхолдерами (`<product-clone>`, `<research-clone>`, `<scratch>`, `<pg16-bin>`); пароли/токены/секреты не публикуются.

| Файл | Содержимое |
| --- | --- |
| `input-control.json` | Точные SHA, diff/границы remediation, blob-хеши неизменных миграций 0001–0005, clean deploy 6 миграций, repeat no-op, guard-отказы, schema fingerprint clean/template, фактический инвентарь схемы/прав/RLS/триггеров, ORM/security grants |
| `product43-pytest.txt` | Независимый прогон 43 продуктовых тестов на чистом клоне: 43 passed / 0 failed / 0 skipped, 3 warnings, 408.98 s |
| `re-audit-pytest.txt` | Независимый набор повторной приёмки (19 тестов, включая характеризации NF-01…NF-08 и полный upgrade 0005→0006): 19 passed |
| `migration-upgrade-pytest.txt` | Отдельный прогон `test_reaudit_migration_upgrade.py` (полный BMSTU 0005, 5 legacy-состояний, ambiguous provenance, schema fingerprint upgrade == clean) |
| `historical-audit17-summary.txt` | Сводка прогона неизменённого исторического набора исходного аудита (`8b179039…`, 17 тестов) на remediated product: 16 failed / 1 passed; старые тесты фиксировали дефекты до 0006 и не используются как критерий приёмки |
| `provenance-audit.json` | Реальный импорт pinned BMSTU: 410→389/21/412/390/1479; 1459/1459/1459; все 1459 `prv.assert_receipt`; 9 sample traces; unknowns/quarantine; перечень компонентов без квитанций; digest/round-trip |
| `benchmark-reaudit.json` | Компактный benchmark 1479/3479/10479 entries: manifest build, validate, activate, read, read_active, verify, digest; все валидации passed/full |

Источник данных: pinned публичный академический срез МГТУ commit `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`; editorial decisions импорта — синтетические accept-решения тестового контура, не официальные внешние решения. Joint-сценарии синтетические и не выдаются за реальное соглашение (T45 OPEN).
