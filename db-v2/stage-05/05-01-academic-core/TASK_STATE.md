# Stage 05.1 — TASK_STATE

- Текущий блок: M5 — импорт реальных данных и первый выпуск.
- Завершено: M0, M1, M2, M3, M4.
- Следующий шаг: реализовать `0005_publication` (pub.release/manifest_entry/validation/activation/publication_event/outbox, trusted policy, validation digest/closure/provenance, atomic activation/rollback/retract/read, joint read conversation), адаптер `adapters/bmstu.py` и импорт реального академического среза МГТУ (включая taxonomy 16/22, карантин 21 offering, неизвестные значения), первый/второй выпуск, тесты M5; закоммитить.
- Открытые риски: объём SQL-функций и строгое разделение ролей; необходимость bootstrap-ролей вне миграций; commit visibility window (recorded_at ≠ commit) остаётся документированным ограничением.
- Репозитории:
  - research: `D:\andromeda-stage05-research` (`db-v2/stage-05-physical-implementation`), база `49935b7`.
  - product: `D:\andromeda-product-stage05` (`db-v2/physical-implementation`), база `70d780f`.
- Запреты соблюдаются: production не опрашивается; существующий backend/frontend не изменяется; Stage 05.2 не начинается.
