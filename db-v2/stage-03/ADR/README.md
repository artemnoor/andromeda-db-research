# ADR Stage 03

Нумерация продолжает ADR Stage 02 (`db-v2/stage-02/ADR/ADR-001…012`). Каждое существенное логическое решение имеет альтернативы, выбор, последствия и проверки. Статус всех ADR — `accepted_stage03_logical` (не физическая реализация, не production).

| ADR | Решение |
|---|---|
| [ADR-013](ADR-013-typed-relational-core.md) | Типизированное реляционное ядро + управляемые справочники/расширения; не универсальная EAV/объектная модель |
| [ADR-014](ADR-014-fact-storage.md) | Хранение фактов: типизированные доменные утверждения + provenance-конверт; не универсальное хранилище фактов |
| [ADR-015](ADR-015-selective-bitemporal.md) | Селективная бивременность: immutable versions/supersedes/recorded_at для критических фактов; не полная бивременность всего |
| [ADR-016](ADR-016-extensibility.md) | Расширяемость: реестр определений + типизированные значения/отношения + специализированные модули; JSONB не ядро (H12.1 DEFER) |
| [ADR-017](ADR-017-derived-projections.md) | Производные представления: полный пересчёт — эталон; release-bound версии/digest/инвалидация/доступ |
| [ADR-018](ADR-018-relationships.md) | Связи: специализированные FK/associative/typed collections + рекурсивный SQL; без отдельной графовой БД |
| [ADR-019](ADR-019-publication.md) | Публикация: локальные неизменяемые ревизии + глобальный manifest/digest + атомарная активация + outbox |
| [ADR-020](ADR-020-identity.md) | Идентичность: внутренний ID + scoped внешние ID + кандидаты/подтверждение + обратимые изменения; авто-слияние запрещено |
| [ADR-021](ADR-021-admission.md) | Приёмные места: ADM-008/009/010 query_kind/полнота/эталонный агрегатор; правила — типизированное дерево/исключения без универсального DSL |
| [ADR-022](ADR-022-provenance.md) | Provenance: source→artifact→document→edition→fragment→observation→claim→evidence→contradiction→decision→accepted_fact receipt |
| [ADR-023](ADR-023-access-control.md) | Доступ: RBAC + RLS/защищённые представления + query-time revocation/authorization_version + threat model owner/definer |
| [ADR-024](ADR-024-multi-university.md) | Несколько университетов: общая модель с областью организации + глобальные/совместные объекты в одном логическом PostgreSQL |
| [ADR-025](ADR-025-taxonomies.md) | Две таксономии 16/22: сохранить раздельно; 16 — продуктовая каноническая, 22 — отдельная/legacy; миграция открыта |
| [ADR-026](ADR-026-recommendation-analytics.md) | Рекомендации/saved results/аналитика — отдельные производные/персональные контуры с версиями/политиками/retention |
| [ADR-027](ADR-027-compatibility.md) | Совместимость: versioned compatibility views + явные исправления ошибочной семантики (P-04/P-21/P-25/P-26/P-27/P-32) и критерии перехода расширений в ядро |
| [ADR-028](ADR-028-completeness-proof-seat-v3.md) | Stage 03.1: формальное доказательство полноты корпуса (`prv.completeness_proof`) + `seat-aggregation-v3`; `seat-aggregation-v2` сохранён как legacy |
| [ADR-029](ADR-029-accepted-fact-receipt.md) | Stage 03.1: `prv.accepted_fact` — квитанция canonical refs+digest; независимый `accepted_value` не хранится |
| [ADR-030](ADR-030-publication-validation-activation.md) | Stage 03.1: immutable release content + append-only validation + activation state; OLD+NEW manifest/release guards, advisory lock |
| [ADR-031](ADR-031-access-revocation-epoch.md) | Stage 03.1: fail-closed scope/valid_period/server identity + epoch emit-gate отзыва с остаточным окном |
| [ADR-032](ADR-032-identity-concurrency-external-id.md) | Stage 03.1: сериализация изменений идентичности + классификация пересечений внешних ID |
| [ADR-033](ADR-033-idempotency-outbox.md) | Stage 03.1: атомарная локальная идемпотентность + state machine длительных операций + связанный outbox |
