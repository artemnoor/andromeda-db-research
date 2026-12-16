# Stage 05.1 — TASK_STATE

- Текущий блок: M2 — организационное ядро.
- Завершено: M0, M1.
- Следующий шаг: реализовать `0002_org_core` (core.organization/external_organization/org_unit/campus/designation/org_relation/joint_agreement/campus_organization), версии с provenance, циклы с учётом времени и advisory-lock, тесты M2; закоммитить.
- Открытые риски: объём SQL-функций и строгое разделение ролей; необходимость bootstrap-ролей вне миграций; commit visibility window (recorded_at ≠ commit) остаётся документированным ограничением.
- Репозитории:
  - research: `D:\andromeda-stage05-research` (`db-v2/stage-05-physical-implementation`), база `49935b7`.
  - product: `D:\andromeda-product-stage05` (`db-v2/physical-implementation`), база `70d780f`.
- Запреты соблюдаются: production не опрашивается; существующий backend/frontend не изменяется; Stage 05.2 не начинается.
