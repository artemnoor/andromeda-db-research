# Stage 05.1 — верификация публикации и выпусков

> Политика: `academic-core-05.1` v1 (seed, `sealed_digest`, обязательные компоненты).
> Тесты: `tests/test_m5_release.py`, `tests/test_m6_provenance_publication.py`,
> `tests/test_m6_recovery.py` на PostgreSQL 16.12.
> Сырые свидетельства: [`raw-results/m6/import-release-evidence.json`](raw-results/m6/import-release-evidence.json),
> [`raw-results/m5/pytest.txt`](raw-results/m5/pytest.txt), [`raw-results/m6/pytest.txt`](raw-results/m6/pytest.txt).

## 1. Первый выпуск `bmstu-academic-core-v1`

- Область: организация МГТУ (`BMSTU_ORGANIZATION_ID` = UUIDv5 DNS `bmstu.ru`), канал `academic`.
- Манифест: 1 479 записей из компонентов реального импорта (разбивка — в `import-report.md`).
- `source_bundle_digest`: `9e23924e238afa37ebe76fb202cd9989fdc00d0d13c59aefa3857c49f4a272b6`.
- Валидация: `status=passed`, `entry_count=1479`,
  `manifest_digest=98f782942209a68457722121b4aa367ab518fe7b887be1aa32c5340f26c8894e`.
- Активация: атомарная, `previous_activation_id=NULL`; `read_active_release` возвращает v1,
  `read_release` — 1 479 entries, `verify_release` — `valid=true`, `entries_checked=1479`.
- Публикация/активация выполнены прикладными ролями `editor` и `reviewer`; созданы `publication_event`
  и парный `outbox_event`.

## 2. Второй выпуск с контролируемыми изменениями `bmstu-academic-core-v2`

В v2 внесены три контролируемых изменения через проверенные API (с решениями редактора и provenance):

1. `prg.rename_program` — новое наименование программы (стабильный `program_id`, новая версия +
   запись `entity_designation`).
2. `core.add_org_unit_version` — новое наименование подразделения (supersedes предыдущей версии).
3. `prg.add_implementation_version` — изменение формы обучения одной реализации (supersedes версии).

Манифест v2 заменяет три version-ref и добавляет новую designation; `supersedes_release_id = v1`.
Результаты:

- валидация v2 `passed`; `manifest_digest(v2) != manifest_digest(v1)`;
- активным становится v2; чтение v2 показывает новые значения полей;
- v1 остаётся неизменяемым: повторное `read_release(v1)` совпадает с чтением до v2, `verify_release(v1)`
  остаётся `valid=true` с исходным digest;
- `verify_release(v2)` — `valid=true`, digest совпадает с валидацией v2;
- историческое чтение `read_release_at` на момент времени между активацией v1 и v2 возвращает v1.

## 3. Конкурентность, rollback, retract, история

- Конкурентная активация v1 и v2 из двух потоков (barrier + advisory lock/атомарная транзакция)
  сериализуется: обе операции успешны, но в `pub.release_activation` остаётся ровно **одна** активная
  запись на `(scope_org_id, channel)`, события/outbox согласованы по количеству.
- Rollback на v1 — новая активация v1; активным становится v1, история v2 сохраняется.
- Повторная активация v2 и `retract_release` с решением reviewer: статус v2 `retracted`,
  `read_active_release` возвращает `no_active_release`, содержимое v2 и его entries доступны для чтения.
- Восстановление v1 после отзыва — снова активный v1 с теми же entries, что и до изменений.

## 4. Негативные проверки

| Сценарий | Ожидание | Факт |
| --- | --- | --- |
| Неполный манифест (только organization) | validation failed с `manifest_incomplete:*`; release остаётся `draft`; активация отклоняется `invalid_release_state`; чтение черновика отклоняется `release_not_published` | PASS |
| Ссылочная не замкнутость (program без зависимостей) | validation failed с `manifest_reference_not_closed:program:...` и `manifest_incomplete:*` | PASS |
| Неизвестная/неактивная версия политики | отклонение `policy_missing_or_inactive` | PASS |
| Добавление entry после валидации | отклонение `release_immutable` | PASS |
| Прямое изменение/удаление manifest entry | отклонение `manifest_immutable` | PASS |
| Прямое изменение/удаление release | отклонение `invalid_release_transition`/`release_immutable_delete` | PASS |
| Изменение canonical `program_version` | отклонение `immutable_record` | PASS |
| Подмена `content_digest`/canonical версии владельцем с обходом триггеров | `activate_release` повторно проверяет и отклоняет (`digest_mismatch`/`validation_superseded`); `verify_release` возвращает `valid=false` | PASS |
| Невалидный temporal-период | `open_with_value` / `invalid_interval`; перекрытие версий сохраняется и даёт `contradictory/overlapping_accepted_versions` | PASS |

## 5. Backup / restore первого выпуска

`tests/test_m6_recovery.py::test_pg_dump_restore_preserves_release_verification`:

- на клоне БД с реальным импортом опубликован и активирован выпуск `backup-release-v1`;
- `pg_dump --format=custom` (PostgreSQL 16.12) снят в изолированную БД;
- выполнено восстановление в чистую БД того же disposable-кластера (`pg_restore --clean --if-exists`),
  восстановлен маркер окружения и роли;
- после restore: `read_active_release` совпадает с исходным (id, digest, entries),
  `verify_release` — `valid=true`, `entries_checked == len(refs)`, digest совпадает;
- выпуск остаётся операционно пригодным: повторная активация после restore успешна.

## 6. Ограничения

- Выпуск фиксирует академический срез; прикладной контур чтения — через `pub.read_*`/`prg.read_joint_implementation`
  (отдельный HTTP/API слой и доставка outbox не входят в Stage 05.1).
- Окно видимости `recorded_at` относительно commit и residual network window после emit gate
  задокументированы в `remaining-limitations.md`.
