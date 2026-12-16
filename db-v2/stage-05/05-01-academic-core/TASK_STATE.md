# Stage 05.1 — TASK_STATE

- Текущий блок: M1 — физический фундамент.
- Завершено: M0.
- Следующий шаг: реализовать `backend/db_v2` каркас, Alembic-цепочку от `0001_foundation`, модели и тесты фундамента; прогнать на изолированном PostgreSQL 16.12; закоммитить.
- Открытые риски: объём SQL-функций и строгое разделение ролей; необходимость bootstrap-ролей вне миграций; commit visibility window (recorded_at ≠ commit) остаётся документированным ограничением.
- Репозитории:
  - research: `D:\andromeda-stage05-research` (`db-v2/stage-05-physical-implementation`), база `49935b7`.
  - product: `D:\andromeda-product-stage05` (`db-v2/physical-implementation`), база `70d780f`.
- Запреты соблюдаются: production не опрашивается; существующий backend/frontend не изменяется; Stage 05.2 не начинается.
