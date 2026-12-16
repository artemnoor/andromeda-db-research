# Stage 05.1 — TASK_STATE

- Текущий блок: M6 — интеграционные испытания и приёмка.
- Завершено: M0, M1, M2, M3, M4, M5.
- Следующий шаг: полный набор A–G на PostgreSQL 16.12 (deploy, integrity, identity, provenance, security including joint/revocation/emit/pooling/direct SQL, publication full matrix, import/restore backup), независимый ревью-проход, документация приёмки, обновление PROJECT_STATE/DECISIONS/OPEN_QUESTIONS, публикация веток, итоговый отчёт.
- Открытые риски: объём SQL-функций и строгое разделение ролей; необходимость bootstrap-ролей вне миграций; commit visibility window (recorded_at ≠ commit) остаётся документированным ограничением.
- Репозитории:
  - research: `D:\andromeda-stage05-research` (`db-v2/stage-05-physical-implementation`), база `49935b7`.
  - product: `D:\andromeda-product-stage05` (`db-v2/physical-implementation`), база `70d780f`.
- Запреты соблюдаются: production не опрашивается; существующий backend/frontend не изменяется; Stage 05.2 не начинается.
