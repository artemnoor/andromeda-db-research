# Stage 05.1.1 — устранение дефектов независимого аудита

Пакет фиксирует исправление 19 подтверждённых дефектов (F-01…F-19), обработку двух
опровергнутых утверждений (REFUTED-01/02), сохранение известных ограничений (KL-01…03)
и внешних блокеров (BLOCKED-01/02) по итогам независимого аудита Stage 05.1.

## Версии и ветки

- **Product:** `artemnoor/andromeda`, ветка `db-v2/physical-implementation`,
  коммит **`91ea1b6bb0a4df5ab4060fc0755f631302c85037`** (от исходного
  `8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a`); ветка опубликована в `origin` без
  merge в `main`.
- **Research:** `artemnoor/andromeda-db-research`, ветка
  `db-v2/stage-05-physical-implementation` (база `57061821a54746625c260dff1893359045d4bb8e`);
  настоящий пакет — в `db-v2/stage-05/05-01-academic-core/remediation/`.
- **Независимый аудит (неизменяемые артефакты):** ветка/коммит
  `8b179039ef55f6ce20a91ba5f6bb8393d03c1093` (`independent-audit/findings.csv`,
  `remediation-plan.md`, `reproduction-tests/`). Исторические файлы аудита не изменялись.
- **Pinned source:** публичный срез МГТУ, commit `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`;
  adapter version `bmstu-academic-core-05.1.1-v1`.
- **Migration head:** `0006_remediation` (новая forward-only миграция; `0001…0005` неизменны).

## Итог remediation

| Область | Результат |
| --- | --- |
| Подтверждённые находки F-01…F-19 | **19/19 исправлены и покрыты регрессионными тестами** (18 новых тестов + обновлённые 25 исходных) |
| REFUTED-01/02 | **2/2**: неверные утверждения документации исправлены, метрики/ORM-контракт приведены к фактам |
| KL-01…KL-03 | **3/3**: сохранены как явные ограничения (не выдаются за исправленные) |
| BLOCKED-01/02 | **2/2**: остаются внешне заблокированными (production parity/PITR/RPO/RTO; T45/реальное соглашение) |
| Product tests | **43 passed / 0 failed / 0 skipped** на свежем клоне коммита `91ea1b6…`, PostgreSQL 16.12 (`377.85 s`) |
| Import | 410 source rows → 389 canonical, 412 observations, 21 quarantined, 390 external IDs, 2 таксономии (16/22), round-trip 1096/0; **1459 claims / 1459 evidence links / 1459 accepted receipts** |
| Reproducibility | Два чистых импорта дают одинаковый `manifest_digest = 64649932adf3960ca9fce137d9bdbef3fff1417da90767047a9f7674cc243fb0` |
| Migration upgrade | 0005→0006 на данных с backfill-report; immutability triggers повторно включены; legacy release помечен `legacy_undeclared` |
| Performance | 1479 → 3479 → 10479 entries: validate `3.32 → 5.05 → 13.08 s` (линейный/предсказуемый рост; benchmark превышает 10k entries) |
| Historical audit suite | 1 passed / 16 failed — ожидаемо: старые тесты фиксировали дефектное поведение или не содержали новых обязательных receipts/грантов; подробно в `raw-results/audit17-on-remediation.md` |
| Решение | **NO self-GO**: результат передаётся на независимую повторную проверку (re-audition); production NO-GO, Stage 05.2/05.3 не начинались |

## Документы пакета

| Документ | Назначение |
| --- | --- |
| [`PLANS.md`](PLANS.md) | план remediation по циклу REPRODUCE → ROOT CAUSE → FIX → REGRESSION → REVIEW → COMMIT |
| [`PROGRESS.md`](PROGRESS.md) | выполнение этапов и проверок |
| [`TASK_STATE.md`](TASK_STATE.md) | текущее состояние, SHA, следующие шаги |
| [`remediation-matrix.csv`](remediation-matrix.csv) | 26 строк по всем находкам аудита (F-01…F-19, REFUTED-01/02, KL-01…03, BLOCKED-01/02) |
| [`regression-results.md`](regression-results.md) | baseline, итоговые 43 теста, исторический audit suite, объяснение ожидаемых падений |
| [`physical-schema-changes.md`](physical-schema-changes.md) | DDL/функции/индексы 0006, ORM-контракт, результаты upgrade |
| [`import-verification.md`](import-verification.md) | реальный импорт, provenance-цепочка, воспроизводимость digest, LF/CRLF |
| [`remaining-limitations.md`](remaining-limitations.md) | остаточные ограничения и блокеры после remediation |
| [`GO-NO-GO.md`](GO-NO-GO.md) | статус готовности к независимой re-audition; явное отсутствие self-GO |
| [`REPRODUCE.md`](REPRODUCE.md) | воспроизведение без локальных путей/секретов |
| [`raw-results/`](raw-results/) | санитизированные логи baseline/final/audit, JSON benchmark и import/migration evidence |
| [`evidence/`](evidence/) | структурированные SHA, schema inventory, карта тестов, fresh-clone verification |

## Границы

Production, БД 1.0, существующие backend/frontend и миграции продукта не затрагивались;
production не опрашивался. `main` не изменялся, Stage 05.2 не начинался. Секреты,
пароли, приватные дампы и локальные абсолютные пути не публикуются.
