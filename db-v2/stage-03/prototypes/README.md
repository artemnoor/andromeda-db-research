# Stage 03 — экспериментальные прототипы

> **Это не схема DB 2.0, не миграция и не production-код.** Прототипы проверяют реализуемость отдельных логических механизмов в изолированном локальном PostgreSQL и удаляются после прогона.

## Файлы
- `pg_smoke_schema.sql` — минимальные таблицы/ограничения/функции/RLS для проверки механизмов (без окончательных типов/индексов/партиций/JSONB).
- `pg_smoke.py` — создаёт временный кластер PostgreSQL, применяет схему, выполняет позитивные/негативные проверки и сохраняет фактические результаты в `raw-results/prototypes/pg-smoke-results.json` и `pg-smoke-raw.log`; кластер останавливается и удаляется.

## Что проверяется (фактические проверки в `pg-smoke-results.json`)
1. `composite_scoped_external_identifier` — составной scoped ключ внешнего идентификатора (издатель/схема/тип/значение/организация/период).
2. `bitemporal_and_unknown` — half-open интервалы, unknown≠0/∞, `known_at` только по `recorded_at`, ретро-версия 500000→520000, будущая граница исключена, обратный интервал/known-null отклонены.
3. `conflicting_claims_preserved` — два конфликтующих claim сохранены; resolved требует decision_ref.
4. `identity_merge_unmerge_cycle` — merge/unmerge без удаления ID; цикл/self merge отклонены триггером/CHECK.
5. `release_manifest_activation_outbox` — неизменяемость validated release/manifest; одна active-активация на channel/scope; draft release не активируется; rollback новой активацией сохраняет историю; outbox + duplicate event applied once.
6. `seat_aggregation_structural_and_reference` — query_kind NOT NULL без default, seat_semantics/subset_direction/CHECK агрегата; AP-01b и AP-26 сверены с эталонным `place_aggregation.py` Stage 02.
7. `extension_registry_typed_values` — unapproved/approved без decision отклонены; ровно один типизированный столбец, соответствие conceptual_type, unit обязательна.
8. `rls_revocation_immediate` — RLS `proto_reader`: 1 строка до отзыва (только разрешённая организация/не revoked), 0 после отзыва; прямой INSERT запрещён; owner/superuser видит все 3 (owner bypass задокументирован).
9. `saved_result_digest_revocation` — server-side SHA-256 CHECK отклоняет подменённый digest; revoke требует revoked_at.
10. `editorial_optimistic_cas_5_editors` — 5 попыток с одной base version: 1 успешна, 4 stale.
11. `projection_freshness_auth_version` — fresh документ виден только при совпадении auth_version; смена auth/status → 0.
12. `idempotency_replay_conflict_db` — same key+digest replay; different digest conflict; одна запись.
13. `publication_failure_rollback` — транзакция с draft-активацией/outbox откатывается без частичных строк.

## Ограничения
- Локальный доступный PostgreSQL — **17.4**; целевая версия продукта — **PostgreSQL 16.12**. Это smoke реализуемости, не parity/производительность/промышленная гарантия; Stage 04 должен повторить на PG16.12.
- Нет нагрузочных/распределённых/многопользовательских испытаний; S19/CAS-симуляция не заменяет пять реальных редакторов; RLS одного кластера не доказывает распределённую безопасность.
- Данные синтетические/прототипные; production не использовался; схема не является окончательной DDL Stage 05.
