# Stage 05.1 — TASK_STATE

- Текущий блок: M4 — идентичность и история.
- Завершено: M0, M1, M2, M3.
- Следующий шаг: реализовать `0004_identity_provenance` (idn.identity_redirect/external_identifier/identity_match/identity_change, merge/split/unmerge/recode/rename, `prv.version_catalog`, `prv.accepted_fact` квитанция без accepted_value, проверка digest по сохранённым данным, темпоральные запросы valid/recorded/unknown/retro/multi-segment), модели, тесты M4; закоммитить.
- Открытые риски: объём SQL-функций и строгое разделение ролей; необходимость bootstrap-ролей вне миграций; commit visibility window (recorded_at ≠ commit) остаётся документированным ограничением.
- Репозитории:
  - research: `D:\andromeda-stage05-research` (`db-v2/stage-05-physical-implementation`), база `49935b7`.
  - product: `D:\andromeda-product-stage05` (`db-v2/physical-implementation`), база `70d780f`.
- Запреты соблюдаются: production не опрашивается; существующий backend/frontend не изменяется; Stage 05.2 не начинается.
