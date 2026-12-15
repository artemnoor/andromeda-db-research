# ADR-021 — Приёмные места и правила поступления: типизированные утверждения, query_kind и ограниченная композиция правил

**Статус:** accepted_stage03_logical. **Связи:** `admission-architecture.md`, `contracts/seat-aggregation.json`, `contracts/requirement-evaluation.json`, ADR-011/012 Stage 02, P-04/P-25, REQ-ADM-04/06/07, INV-ADM-001…007.

## Контекст
Наивный `places` пула + SUM дал 7356 (сумма вместимостей пулов) и 10758 при JOIN связей — неверная общая вместимость (P-04). Общий пул 100 на программы A/B не означает выделение 100 каждой; отсутствие dedicated-распределения — unknown, не 0/вместимость пула. Неполное покрытие целей (A=60, B отсутствует) не должно давать exact=60. Правила поступления имеют AND/OR/AT_LEAST, исключения с приоритетами; глобальный победитель подавлял независимые исключения (Defect E).

## Альтернативы
**Места:** (A) одно поле places — отвергнуто; (B) отдельные сущности pool_capacity/dedicated_allocation/enrollment — избыточно; (C) **ADM-008 с seat_semantics/quantity_semantics/scope + ADM-009 отношения + ADM-010 query_kind/completeness/bounds + единый агрегатор seat-aggregation-v2** — принято.
**Правила:** (A) глобальный приоритет — отвергнуто; (B) полный SAT/DSL — избыточно; (C) **типизированное дерево + исключения-эффекты с композицией, priority только для конкретного конфликта, tie→indeterminate, unknown≠false** — принято.

## Решение
Логические структуры `adm.seat_allocation`, `adm.allocation_relation`, `adm.seat_aggregate` (derived), `adm.offering_pool_participation` без мест; `adm.requirement_rule_set/node/exception/achievement_rule/fact/evaluation`. `query_kind` обязателен (7 значений, без default); контекст требует campaign_ref + корректный as_of; exact только при полном известном контексте, union_completeness=complete и coverage_completeness=complete/missing_targets=[]; иначе partial_lower_bound/indeterminate/conflict/unknown/not_applicable/invalid_context; value только у exact. Семантика Stage 02 `place_aggregation.py`/`requirement_engine.py` не переписывается; API/UI вызывают эталонный агрегатор, клиенты не считают независимо. Полнота источника/среза подтверждается контрактом (один известный allocation не доказывает отсутствия других). Универсальный Rule DSL/исполнение произвольного кода запрещены.

## Последствия
- (+) Устраняет двойной учёт/ложный exact; честные unknown/conflict/bounds; воспроизводимость правил; совместимость с Stage02 334 тестами.
- (−) Требуется собирать доказательства отношений/покрытия; API/UI должны измениться (P-04/P-25 закрываются Stage05/06); 50 NULL/80 конфликтов/104 evidence gap остаются данными.
- Проверки: Stage02 AP-01…29 (57 queries) + 334 tests; Stage03 contracts/guards; PG T06; mutation M01–M06/M19/M20; regression import aggregator.
