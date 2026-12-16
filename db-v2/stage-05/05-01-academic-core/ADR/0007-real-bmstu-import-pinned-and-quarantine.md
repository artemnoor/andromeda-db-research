# ADR-007 — Импорт реального академического среза МГТУ: pinned SHA, unknown и карантин

- Статус: принято (Stage 05.1)
- Контекст: нужен реальный, воспроизводимый и безопасный набор данных без production и приватных
  дампов; неполные строки нельзя выдумывать или молча терять.
- Решение: адаптер `adapters/bmstu.py` читает публичный bundle на commit `70d780f...`, проверяет
  SHA-256 семи файлов и `SourceIntegrityError` при подмене. Импортируются только академические
  семейства (`universities`, `departments`, `directions`, `educational_programs`, `program_offerings`)
  и две раздельные таксономии 16/22. Строки с отсутствующей ссылкой на программу (21 offering)
  помещаются в `ing.quarantine_item` с сырым payload и причиной. Неизвестные форма/язык/стандарт/
  кампус сохраняются явными статусами, стандарты/соглашения/кампусы не выдумываются. Импорт
  идемпотентен по run key/digest; повтор возвращает сохранённые counts, конфликт digest отклоняется.
- Последствия: 410 source rows → 389 canonical, 412 observations, 21 quarantined, 390 external IDs,
  round-trip 1096/0 ошибок; историческая taxonomy-22 migration не выполнялась. Проверено
  `test_m5_import.py` и `import-report.md`.
