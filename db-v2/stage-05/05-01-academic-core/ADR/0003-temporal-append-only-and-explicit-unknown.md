# ADR-003 — Append-only версии, полуинтервалы и явная неизвестность

- Статус: принято (Stage 05.1)
- Контекст: академические данные меняются во времени, имеют неполные периоды и разные состояния
  неизвестности; нельзя путать «неизвестно» с нулём/пустым значением/бесконечностью.
- Решение: canonical-сущности имеют стабильный UUID, а изменения оформляются новыми строками
  `*_version` с `valid_from/valid_to`, флагами `valid_from_open/valid_to_open`, `recorded_at`,
  `supersedes_version_id`, `observation_id`, `decision_id`. Интервалы полуоткрытые `[from, to)`;
  комбинации проверяются CHECK/guard-триггерами (`open_with_value`, `invalid_interval`).
  Статусы `known/not_stated/unverified/unknown/partial` различаются. `prv.canonical_version_at`
  возвращает версию на момент времени знания и явно сообщает `contradictory/overlapping_accepted_versions`
  при сохранённом противоречии.
- Последствия: история не перезаписывается; перекрытия сохраняются до решения редактора; commit-time
  visibility window не моделируется (см. remaining-limitations). Проверено M1–M4, M6 temporal test.
