# Stage 05.1 — TASK_STATE

- Текущий блок: M3 — академические программы.
- Завершено: M0, M1, M2.
- Следующий шаг: реализовать `0003_academic` (cls taxonomy/version/category, prg classifier_entry/education_level/study_form/direction/education_standard/program/profile/implementation + связи program_owner/program_unit/implementation_unit/implementation_campus/participant/program_relation, циклы taxonomy/successor, joint-программа, неизвестные значения), модели, тесты M3; закоммитить.
- Открытые риски: объём SQL-функций и строгое разделение ролей; необходимость bootstrap-ролей вне миграций; commit visibility window (recorded_at ≠ commit) остаётся документированным ограничением.
- Репозитории:
  - research: `D:\andromeda-stage05-research` (`db-v2/stage-05-physical-implementation`), база `49935b7`.
  - product: `D:\andromeda-product-stage05` (`db-v2/physical-implementation`), база `70d780f`.
- Запреты соблюдаются: production не опрашивается; существующий backend/frontend не изменяется; Stage 05.2 не начинается.
