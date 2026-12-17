# Stage 05.1 — физическая реализация академического ядра Andromeda DB 2.0

Изолированная физическая реализация первого среза DB 2.0 на PostgreSQL 16.12: организационное и
академическое ядро, идентичность и история, provenance, права/безопасность, импорт реального
академического среза МГТУ, публикация первого и второго выпусков, тесты M0–M6 и документация приёмки.

- Research-ветка: `db-v2/stage-05-physical-implementation` (от `49935b7e229d0e0b28e0c9fad668b2a23b7f28e2`).
- Product-ветка: `db-v2/physical-implementation` (от `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`), код в
  `backend/db_v2` — изолированный контур, не затрагивающий DB 1.0/backend/frontend/production.
- Production не опрашивался; приватные дампы и секреты не публиковались.

## Итог

- **25 passed / 0 failed / 0 skipped** на PostgreSQL 16.12 (`server_version_num = 160012`).
- Схема: **79 таблиц + 1 view**, 8 прикладных схем (`gov`, `ing`, `idn`, `prv`, `core`, `cls`, `prg`,
  `pub`), 153 функции (93 `SECURITY DEFINER`), 79/79 RLS default-deny, 0 табличных грантов и 0
  `PUBLIC EXECUTE` у прикладных ролей.
- Реальный импорт МГТУ: 410 source rows → 389 canonical, 412 observations, 21 quarantined
  (`missing_program_reference`), 390 внешних ID, 2 таксономии (16/22), round-trip 1096 проверок / 0 ошибок.
- Первый выпуск: 1 479 entries, digest
  `98f782942209a68457722121b4aa367ab518fe7b887be1aa32c5340f26c8894e`, `verify_release.valid=true`.
- Второй выпуск: контролируемые изменения (наименование программы, подразделение, форма реализации),
  историческое чтение, конкурентная активация, rollback/retract, неизменяемость.
- **Решение (историческая самооценка до аудита): CONDITIONAL GO** для изолированного контура; **NO-GO для production** и Stage 05.2/05.3
  (см. [`GO-NO-GO.md`](GO-NO-GO.md)).
- **Статус после независимого аудита и remediation 05.1.1:** аудит `8b179039ef55f6ce20a91ba5f6bb8393d03c1093`
  подтвердил 19 дефектов (F-01…F-19); remediation выполнена в product `91ea1b6bb0a4df5ab4060fc0755f631302c85037`
  (0006_remediation, 43/43 тестов на fresh clone, воспроизводимый импорт с 1459 receipts). Финальный GO
  не объявляется — итог передан на независимую re-audition; см. [`remediation/README.md`](remediation/README.md)
  и [`remediation/GO-NO-GO.md`](remediation/GO-NO-GO.md).

## Обязательные артефакты

| Артефакт | Содержание |
| --- | --- |
| [`PLANS.md`](PLANS.md) | план Stage 05.1 и критерии M0–M6 |
| [`PROGRESS.md`](PROGRESS.md) | статус блоков M0–M6 |
| [`TASK_STATE.md`](TASK_STATE.md) | текущее состояние работ |
| [`physical-model.md`](physical-model.md) | физическая модель, схемы, temporal/provenance/security/publication |
| [`physical-erd.mmd`](physical-erd.mmd) | Mermaid ERD ключевых сущностей |
| [`migration-inventory.csv`](migration-inventory.csv) | инвентаризация 5 миграций (объекты/строки/назначение) |
| [`physical-mapping.csv`](physical-mapping.csv) | соответствие логических концептов физическим объектам |
| [`invariant-verification.csv`](invariant-verification.csv) | инварианты, механизмы и тесты (PASS/PARTIAL/DEFERRED) |
| [`access-matrix.csv`](access-matrix.csv) | роли, привилегии, функции, ограничения доступа |
| [`import-report.md`](import-report.md) | реальный импорт МГТУ, counts, quarantine, unknown, round-trip |
| [`release-verification.md`](release-verification.md) | v1/v2, digests, concurrency, rollback/retract, backup/restore |
| [`test-results.md`](test-results.md) | результаты 25 тестов и матрица M6 A–G |
| [`defects-and-fixes.csv`](defects-and-fixes.csv) | найденные дефекты и исправления |
| [`remaining-limitations.md`](remaining-limitations.md) | ограничения и остаточные риски |
| [`GO-NO-GO.md`](GO-NO-GO.md) | итоговое решение и условия |
| [`REPRODUCE.md`](REPRODUCE.md) | команды воспроизведения и fresh-clone проверки |
| [`ADR/`](ADR/README.md) | ADR-001 … ADR-007 |
| [`raw-results/`](raw-results/) | сырые результаты pytest, deploy и import/release evidence |
| [`evidence/`](evidence/) | входной контроль M0 и инвентаризация физической схемы |

## Ключевые ограничения (кратко)

`recorded_at` ≠ commit visibility window; T45 и S15–S19/S17 остаются OPEN; taxonomy-22 historical
migration (14 915/4 240 needs_review) не выполнялась; реальное совместное соглашение не проверялось
(joint-сценарий синтетический); owner/DBA bypass и остаточное сетевое окно после `emit_gate`;
production parity/PITR/RPO/RTO не проверялись; ADM/CUR/CAR отложены на Stage 05.2/05.3.
Полный список — в [`remaining-limitations.md`](remaining-limitations.md).
