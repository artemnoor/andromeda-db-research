# Stage 03 / 03.1 — экспериментальные прототипы

> **Это не схема DB 2.0, не миграция и не production-код.** Прототипы проверяют реализуемость логических механизмов в изолированном собственном временном кластере PostgreSQL и удаляются после прогона. Чужие кластеры (включая существующий `data-current`) и production не используются.

## Файлы
- `pg_smoke_schema.sql` — минимальные таблицы/ограничения/функции/триггеры/RLS для проверки механизмов Stage 03.1 (без окончательных типов/индексов/партиций/JSONB/DDL продукта).
- `pg_smoke.py` — создаёт временный кластер на свободном порту/в отдельном каталоге, применяет схему, выполняет 18 позитивных/негативных/конкурентных проверок, записывает `raw-results/prototypes/pg-smoke-results.json` (с `postgres_version` из `SHOW server_version`, `is_pg16_12`) и санитизированный `pg-smoke-raw.log`, затем останавливает и удаляет кластер.

## Проверки Stage 03.1 (фактические результаты в `pg-smoke-results.json`, PostgreSQL 16.12 — 18/18 checks)

1. `external_identifier_overlap_and_reuse` — scoped natural key; new_scope/replay; overlap different entity conflict; disjoint reuse after period создаёт кандидат без auto-merge; unknown period review; editorial_overlap с decision_ref; single UNIQUE по периоду не используется.
2. `bitemporal_unknown_and_receipt` — half-open/unknown не ∞; explicit open_start работает, NULL без open — unknown; known_at только recorded_at; 500000→520000; reversed/known-null отклонены; accepted_fact receipt не имеет колонки `accepted_value`, derived read возвращает каноническое значение, digest mismatch отклонён.
3. `conflicting_claims_preserved` — конфликтующие claim сохранены; resolved требует decision_ref.
4. `identity_merge_unmerge_split` — merge/unmerge/split без удаления ID; цикл/self merge/повтор split отклонены; replay split.
5. `release_validation_activation_immutability` — immutable release content, append-only `release_validation` bound to manifest_digest, OLD+NEW manifest guards/delete/update/перемещение validated↔draft запрещены, failed validation сохранена, успешная валидация/активация/rollback, статус релиза остаётся validated (active derived), outbox 3, rollback transaction без частичных строк.
6. `seat_v3_completeness_proof_and_stage02_reference` — `completeness_proof` CHECK/статусы; v2 legacy exact; v3 exact без proof/partial/expired/scope mismatch отклонён; v3 exact с complete proof принят; AP-01b/AP-26 сверены со Stage02 `place_aggregation.py`.
7. `extension_registry_strengthened` — proposed→approved с decision, content immutable, duplicate key/version, core_conflict, invalid applies_to, type/unit/owner/cardinality/archive/duplicate rejected; typed value принят.
8. `access_fail_closed_revocation_epoch` — RLS allow=1; expired/future/unknown/omitted scope deny; unrestricted/not_applicable semantics; stale epoch/RR snapshot emit forbidden; revoke epoch=2; после revoke RLS=0 и emit denied:revoked; прямой INSERT запрещён; owner/superuser видит все строки (bypass задокументирован).
9. `saved_result_digest_revocation` — server-side SHA-256 CHECK отклоняет подменённый digest; revoke требует revoked_at.
10. `editorial_optimistic_cas_5_editors` — 5 попыток с одной base version: 1 успешна, 4 stale.
11. `projection_freshness_auth_version` — fresh документ виден только при совпадении auth_version; смена auth/status → 0.
12. `idempotency_atomic_and_long_states` — insert-on-conflict new/replay/conflict; одна запись/эффект; effect failure rollback без резервирования и успешный retry; long command received→in_progress→failed_retryable→in_progress→completed, запрещённые переходы.
13. `outbox_effect_processed_atomic` — effect+processed_event вместе; duplicate без второго эффекта; fail_effect откатывает оба; processed без effect отвергается FK/проверкой.
14. `concurrent_publication_activation` — два параллельных psql-сеанса активируют два validated-релиза в одной channel/scope: advisory xact lock сериализует, история 2, ровно одна active, одна completed, outbox 2.
15. `concurrent_identity_merge_cycle` — два параллельных встречных merge A→B/B→A: один applies, второй rejected cycle/already_merged, ровно один merged object, цикла нет.
16. `concurrent_idempotent_command` — два параллельных одинаковых ключа (первый держит транзакцию/effect, второй ждёт unique): first new, second replay, один effect/одна запись.
17. `concurrent_revoke_emit_gate_lock` — emit под shared xact advisory lock удерживает транзакцию, revoke ждёт освобождения (elapsed ≥0.7s), затем коммитит; post-revoke emit denied:revoked/stale_epoch.
18. `completeness_proof_negative_statuses` — superseded/contradictory proof не разрешают v3 exact; CHECK статусов enforced.

## Исторические и неуспешные результаты (не удаляются)

- `raw-results/prototypes/pg-smoke-results-stage03-pg17.json`, `pg-smoke-raw-stage03-pg17.log` — Stage 03 historical smoke на PostgreSQL 17 (13/13), не выдаётся за PG16.12 parity.
- `raw-results/prototypes/pg-smoke-results-attempt1-failed.json`, `pg-smoke-raw-attempt1-failed.log` — Stage 03 attempt1 11/13 (D-13/D-14).
- `raw-results/prototypes/pg-smoke-attempt1-stage031-failed.txt` — Stage 03.1 attempt1 15/18 (3 ошибки схемы/данных/теста этапа 03.1), исправлены до 18/18.

## Ограничения

- Целевая версия — **PostgreSQL 16.12**; Stage 03.1 prototype выполнен на изолированном PostgreSQL 16.12 (`server_version=16.12`), но это smoke реализуемости логических механизмов, не финальная физическая схема, не миграция, не production parity и не нагрузочный тест.
- Нет длительных нагрузочных/распределённых/многопользовательских испытаний; S19/CAS-симуляция не заменяет пять реальных редакторов; RLS одного кластера не доказывает распределённую безопасность; owner/DBA bypass и остаточное сетевое окно emit-gate документированы.
- Данные синтетические/прототипные; production не использовался; схема не является окончательной DDL Stage 05.
