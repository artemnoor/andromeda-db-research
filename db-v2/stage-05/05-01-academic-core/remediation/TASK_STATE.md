# TASK_STATE — Stage 05.1.1 remediation

- **Статус:** remediation завершена, результаты опубликованы в рабочих ветках и готовы к
  независимой повторной проверке (re-audition). Финальный GO не объявляется.
- **Product:** ветка `db-v2/physical-implementation`, коммит
  `91ea1b6bb0a4df5ab4060fc0755f631302c85037` (parent `8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a`);
  `main` не изменялся.
- **Research:** ветка `db-v2/stage-05-physical-implementation` (база
  `57061821a54746625c260dff1893359045d4bb8e`), пакет
  `db-v2/stage-05/05-01-academic-core/remediation/`; текущий коммит пакета — в журнале
  ветки `db-v2/stage-05-physical-implementation`.
- **Аудит:** независимый аудит `8b179039ef55f6ce20a91ba5f6bb8393d03c1093`; его артефакты
  и тесты не изменялись.
- **Миграция:** `0006_remediation` (новая, forward-only); `0001…0005` не изменены.
- **Адаптер:** `bmstu-academic-core-05.1.1-v1`, pinned source
  `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`; canonical LF git-blob SHA-256; реальный импорт
  создаёт claims/evidence/receipts (1459/1459/1459), digest воспроизводим
  (`64649932adf3960ca9fce137d9bdbef3fff1417da90767047a9f7674cc243fb0`).
- **Тесты:** 43 passed / 0 failed / 0 skipped на свежем клоне product `91ea1b6…`
  (PostgreSQL 16.12, 377.85 s); 25 исходных + 18 новых remediation тестов.
- **Матрица находок:** 26 строк — 19 FIXED, 2 REFUTED_DOCUMENTED, 3 ACCEPTED_LIMITATION,
  2 BLOCKED_EXTERNAL (`remediation-matrix.csv`).
- **Известные ограничения/блокеры:** commit-time visibility (KL-01); owner/DBA bypass и
  сетевое окно (KL-02); T45/реальное соглашение/taxonomy-22 (KL-03); production
  parity/PITR/RPO/RTO (BLOCKED-01); слепая проверка нового вуза/реальное соглашение
  (BLOCKED-02).
- **Следующие шаги:** независимая re-audition; отдельное решение по production и Stage 05.2.

## Запреты соблюдены

- Production, БД 1.0, существующие backend/frontend/миграции не изменялись и не опрашивались.
- Merge в `main` не выполнялся; Stage 05.2/05.3 не начинались.
- Секреты, пароли, приватные дампы, персональные данные и локальные абсолютные пути не
  публиковались.
