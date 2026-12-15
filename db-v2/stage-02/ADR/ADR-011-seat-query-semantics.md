# ADR-011 — Семантика запроса мест и единый эталонный агрегатор

**Статус:** принято в Stage 02.1 (2026-12-15), дополняет ADR-003. **Связи:** `ADM-008/009/010`, `INV-ADM-001/002/006/007`, `REQ-ADM-06/07`, `semantic-contract.md`, `place_aggregation.py`.

## Контекст

Внешнее ревью `81cad56` установило: (1) общий пул 100 на программы A/B выдавался за `dedicated=100` для A; (2) `semantic_engine` имел вторую, расходящуюся реализацию суммирования (принимал `exact=200` для равных множеств 100+100); (3) неполный контекст распределений (повтор ID, разные target_refs, противоречия, subset, родитель/ребёнок, кампании, периоды, полнота) приводил к неверным суммам; (4) `7356` по 940 пулам могло восприниматься как общее число мест приёма.

## Рассмотренные варианты

1. Оставить `places` пула и «умный» SUM с эвристиками — отвергнуто: смешивает вместимость, выделение и занятость; порядок/эвристики недоказуемы.
2. Ввести отдельную сущность `pool_capacity` + отдельную `allocation` + отдельную `enrollment` для каждого смысла — отвергнуто как избыточное размножение: `ADM-008` — уже типизированное утверждение; достаточно обязательного `seat_semantics` и `query_kind`.
3. **Принято:** `ADM-008` с обязательным `seat_semantics` (`pool_capacity/dedicated_allocation/quota_component/observed_enrollment/aggregate_total/unknown`), `beneficiary_refs`, `campaign_ref`; `ADM-010` с `query_kind`, `query_targets`, `query_context`, `completeness`, bounds; **один** эталонный `aggregate_places` (версия `seat-aggregation-v2`), который используют и reference-ответы, и валидатор сохранённых `ADM-010`.

## Контракт

- `query_kind` обязателен: `pool_capacity`, `accessible_competition_capacity`, `dedicated_allocation`, `sum_dedicated_allocations`, `aggregate_capacity`, `observed_enrollment`, `single_allocation`.
- Отсутствие dedicated-распределения → `status=unknown`, причина `dedicated_distribution_not_stated` (не 0 и не вместимость пула).
- Отсутствие отношения ≠ `disjoint`. Поддерживаются `equal`, `disjoint`, `partial`, `subset` (с явным `subset_direction`), `unknown`; `exact` только при полном покрытии и известных количествах; иначе `partial_lower_bound`/`indeterminate` (bounds `[max,sum]`), `conflict`, `unknown`, `not_applicable`, `invalid_context`.
- Повтор ID: canonical payload по всем семантическим полям; несовместимое различие → `conflict`; одинаковый повтор идемпотентен.
- Отсутствующий период/кампания/контекст → `uncertain_scope`, не exact; кампании/этапы/организации/уровни/формы/финансирование/квоты разделены.
- Валидатор `ADM-010` проверяет `rule_version="seat-aggregation-v2"`, статус, значение/границы, полноту, `included_allocations`. Корректность самого агрегатора доказывается отдельным конечным множественным оракулом и mutation testing.

## Последствия

- (+) Устраняет Defects A/B/C; UI/API обязаны показывать `query_kind` и не подменять «выделено» доступной вместимостью.
- (+) Реальный МГТУ: 890 per-pool exact, 50 unknown; 7356 — только сумма вместимостей; all-pools/offerings `indeterminate` при отсутствии отношений.
- (−) Требуется собирать доказательства отношений между пулами для точных агрегатов; до этого API возвращает границы/воздержание.
- (?) Физическая реализация `ADM-008/009/010` — Stage 03–05; текущий этап не проектирует SQL/JSONB/индексы.
