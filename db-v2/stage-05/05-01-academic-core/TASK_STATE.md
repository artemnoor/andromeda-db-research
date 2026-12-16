# Stage 05.1 — TASK_STATE

- Текущий блок: Stage 05.1 завершён (M0–M6), документация и ветки подготовлены к публикации.
- Завершено: M0, M1, M2, M3, M4, M5, M6.
- Результат: 25 passed / 0 failed / 0 skipped на PostgreSQL 16.12; реальный импорт МГТУ (410→389, 21
  quarantine, 390 external ID, taxonomy 16/22, round-trip 1096/0), выпуски v1 (1479 entries, digest
  `98f78294…`) и v2, конкурентная активация/rollback/retract/историческое чтение, backup/restore,
  deploy/повтор/guard, security matrix/RLS/direct SQL/revocation/joint.
- Решение: **CONDITIONAL GO** для изолированного контура; **NO-GO** для production и Stage 05.2/05.3.
- Следующий шаг: финальный полный pytest с verbose-выводом в `raw-results/m6/pytest.txt`, fresh-clone
  smoke, коммиты product/research, push обеих веток без force/merge main, итоговый отчёт пользователю.
- Открытые ограничения: `recorded_at` ≠ commit visibility window; T45 и S15–S19/S17 OPEN; taxonomy-22
  historical migration (14 915/4 240 needs_review) не выполнялась; реальное совместное соглашение не
  проверялось (joint-сценарий синтетический); owner/DBA bypass; остаточное сетевое окно после
  `emit_gate`; production parity/PITR/RPO/RTO не проверялись; ADM/CUR/CAR отложены на 05.2/05.3.
- Репозитории:
  - research: `D:\andromeda-stage05-research` (`db-v2/stage-05-physical-implementation`), база `49935b7`.
  - product: `D:\andromeda-product-stage05` (`db-v2/physical-implementation`), база `70d780f`.
- Запреты соблюдаются: production не опрашивается; существующий backend/frontend и миграции DB 1.0 не
  изменяются; Stage 05.2 не начинается; секреты/приватные дампы не публикуются.
