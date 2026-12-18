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

## Stage 05.1.1 remediation (2026-12-17) — актуальный статус

- Независимый аудит `8b179039ef55f6ce20a91ba5f6bb8393d03c1093` подтвердил 19 дефектов (F-01…F-19) в
  Stage 05.1; прежняя самооценка CONDITIONAL GO признана недействительной как основание для приёмки.
- Remediation выполнена в product `db-v2/physical-implementation`, коммит
  `91ea1b6bb0a4df5ab4060fc0755f631302c85037` (новая forward-only `0006_remediation`; `0001…0005` неизменны).
- Fresh clone: **43 passed / 0 failed / 0 skipped** на PostgreSQL 16.12 (377.85 s); реальный импорт:
  1459 claims / 1459 evidence links / 1459 accepted receipts, воспроизводимый
  `manifest_digest=64649932adf3960ca9fce137d9bdbef3fff1417da90767047a9f7674cc243fb0`; upgrade 0005→0006
  с данными PASS; benchmark 10479 entries PASS (validate 3.32→5.05→13.08 s для 1479→3479→10479).
- Пакет: [`remediation/README.md`](remediation/README.md) (26 строк матрицы: 19 FIXED, 2
  REFUTED_DOCUMENTED, 3 ACCEPTED_LIMITATION, 2 BLOCKED_EXTERNAL).
- Решение: **NO self-GO** — результат передан на независимую re-audition
  ([`remediation/GO-NO-GO.md`](remediation/GO-NO-GO.md)); production NO-GO, Stage 05.2/05.3 не начинались.
- Открытые ограничения/блокеры: KL-01 commit visibility; KL-02 owner/DBA/сеть/outbox; KL-03 T45/
  taxonomy-22/21 quarantine; BLOCKED-01 production parity/PITR/RPO/RTO; BLOCKED-02 слепая проверка/
  реальное соглашение.

## Stage 05.1.2 · 2026-12-18

Исходный product 91ea1b6, research 69530c7 и повторный аудит 2254934. В обеих рабочих ветках codex/stage-05-1-2 подготовлены изменения только для академического контура. Product ebcd50f включает 0007_integrity и 0008_quarantine. Сохранены 12 Git-объектов SQL и Alembic ревизий 0001–0006. Область проверки — локальный PostgreSQL 16.12. Решение о приёмке остаётся за отдельным аудитом.

Итог Stage 05.1.2. На чистом клоне ebcd50f прошли 67 продуктовых и 21 дополнительная проверка. Сверены 7 395 записей v1 и 1 459 цепей на новом импорте МГТУ. В матрице 14 PASS и 7 PARTIAL. Ожидается независимый аудит. Production и Stage 05.2/05.3 закрыты. [Пакет проверки](remediation-02/README.md).
