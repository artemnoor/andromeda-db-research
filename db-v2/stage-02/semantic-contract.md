# Stage 02.1 — Semantic contract (single reference overview)

> Единая точка входа в предметные контракты Stage 02.1. Документ не заменяет `domain-model.json`/JSON Schema (структурная истина) и профильные документы, а фиксирует, какой модуль является эталоном для каждого поведения.

## 1. Авторитетные источники

| Вид артефакта | Авторитетный источник | Производные представления |
|---|---|---|
| Сущности, атрибуты, связи, инварианты, требования, свидетельства | `validation/model_data.py`, `model_relations.py`, `model_registry.py` → `build_model.py` | `domain-model.json`, `domain-model.schema.json`, `entities.csv`, `attributes.csv`, `relationships.csv`, `business-invariants.csv`, `requirements-traceability.csv`, `conceptual-erd.mmd` |
| Семантика мест | `validation/place_aggregation.py::aggregate_places` (`seat-aggregation-v2`) | `ADM-008/009/010`, `admission-model.md`, `fixtures/admission_places.json`, тесты мест |
| Проверка сохранённых агрегатов | `validation/semantic_engine.py::_check_aggregates_common_oracle` → вызывает единый `place_aggregation.py` | `INV-ADM-002` |
| Требования и исключения | `validation/requirement_engine.py::evaluate_rule_set` | `fixtures/requirements.json`, `admission-model.md` §6 |
| Темпоральные запросы | `validation/temporal_identity.py::value_at/bitemporal_value_at/known_at/published_at/retro_correct` | `temporal-semantics.md` |
| Идентичность | `validation/temporal_identity.py::candidate_match/apply_identity_change/dedupe_observations` | `identity-model.md` |
| Реальные данные МГТУ | `validation/analyze_real_bundle.py` (read-only, публичный checkout `70d780f`) | `raw-results/bmstu-bundle-analysis.json` |
| Расширенные ИТМО/УрФУ | `fixtures/build_fixtures.py` + `fixtures/build_places_fixture.py`, `validation/build_audits.py` | `fixtures/real_*.json`, `university-validation.md`, `raw-results/` |

Правило: при расхождении документации и машинного кода приоритет у машинного эталона; документация должна быть исправлена в том же коммите. Исторические материалы Stage 02 (`81cad56`) не переписываются — они доступны в Git-истории; новые правила описаны здесь и в ADR.

## 2. Контракт количества мест (кратко)

`ADM-008` различает:

- `seat_semantics`: `pool_capacity | dedicated_allocation | quota_component | observed_enrollment | aggregate_total | unknown`;
- `quantity_semantics`: происхождение оценки (`official_asserted | computed | aggregated | quota_component | total`);
- `target_refs` — предмет утверждения; `beneficiary_refs` — получатели (для общего пула);
- `drive/context`: `campaign_ref`, `valid_period`, `funding_type_ref`, `quota_type_ref`, `status`.

`ADM-010.query_kind` обязателен: `pool_capacity`, `accessible_competition_capacity`, `dedicated_allocation`, `sum_dedicated_allocations`, `aggregate_capacity`, `observed_enrollment`, `single_allocation`. Отсутствующее, пустое, нестроковое или неподдерживаемое значение — ошибка входа (`AllocationInputError`); неявный default (включая `aggregate_capacity`) запрещён. Значение `exact` всегда сопровождается `query_kind`, `completeness=complete`, `included`, `excluded`, `reasons` и доказанной областью. Отсутствие dedicated-распределения → `unknown`, не 0 и не вместимость общего пула.

**Условия допустимости `exact` (все обязательны):**

1. `query_kind` явно задан и поддерживается; `target_ids` непусты.
2. `query_context` содержит известные непустые `campaign_ref` и корректный `as_of` (ISO-дата). Отсутствие или неизвестное значение required-параметра → `invalid_context` (`missing_query_context:<dim>`, `unknown_query_context:<dim>`); неизвестный wrapper любого фильтра → `invalid_context`; некорректная дата → `invalid_context` (`invalid_query_context:as_of`). Верхнеуровневые `campaign_ref`/`as_of`/измерения контекста эквивалентны полям `context`.
3. Каждое включённое распределение: `status=accepted`; известный `valid_period`, активный на `as_of`; известная кампания, совпадающая с `campaign_ref` запроса; для каждого заданного в запросе измерения контекста — известное совпадающее значение. Отсутствующее/неизвестное поле контекста или периода распределения → `uncertain_scope`, не соответствие и не exact.
4. Scope-измерения (`stage_ref`, `organization_ref`, `level_ref`, `study_form`), не заданные в запросе, не имеют более одного известного значения среди подходящих распределений; иначе `invalid_context` (`ambiguous_context:<dim>`). Фильтры `funding_type_ref`/`quota_type_ref`/`basis_ref` применяются, если заданы; при их отсутствии объединение по оси допустимо только при доказанной `disjoint`/`equal`/`subset`-структуре, иначе результат не exact.
5. Полнота объединения известных распределений (`union_completeness=complete`): все максимальные множества попарно `disjoint`/`equal`/`subset` с известными количествами, без `uncertain_scope`, противоречий и конфликтов ID.
6. Полнота покрытия запрошенных целей (`coverage_completeness=complete`, `missing_targets=[]`): каждая цель из `query_targets` покрыта хотя бы одним определённым кандидатом. Известная часть при неполном покрытии не даёт `exact`: результат `partial_lower_bound` с `lower_bound` объединения известных распределений, `value=null`, `completeness=known_subset`, `union_completeness=complete`, `coverage_completeness=partial`, reason `incomplete_target_coverage`.

`union_completeness` (полнота объединения известных распределений) и `coverage_completeness` (полнота покрытия запрошенной области) — разные поля; `completeness` — итоговая полнота, равная `complete` только когда обе полны. Результат также содержит `covered_targets`, `missing_targets`, `context`.

**Правила вывода:**

- `exact` только если все максимальные множества покрыты и попарно `disjoint`/`equal`/`subset` с известными количествами, соблюдены условия 1–6 и контекст однозначен;
- отсутствие отношения = неизвестное отношение, не `disjoint`;
- `equal` с разными количествами, `subset` с `|A|>|B|`, противоречивые отношения, повтор ID с иным payload → `conflict`;
- `subset` — только по явному `subset_direction`; цикл включений — равенство; родитель не делает детей непересекающимися;
- кампании/этапы/организации/уровни/формы не смешиваются без явного выбора/фильтра; фильтры финансирования/квоты/основания применяются, если заданы, а без них объединение осей требует доказанной set-структуры; неизвестный контекст/период → `uncertain_scope` либо `invalid_context`, не точный результат;
- неизвестное количество/неизвестное пересечение → `indeterminate` или `partial_lower_bound` с обоснованными границами; `0` — известное значение.

## 3. Контракт исключений при поступлении

- `applicability_condition` — условие применимости исключения; `added_condition_expression` — добавляемое условие (`add_condition`); `condition_expression` — legacy-совместимость;
- приоритет разрешает только конкретный конфликт эффектов на одной области/операции; совместимые исключения применяются вместе;
- конфликтующие эффекты равного приоритета → `indeterminate` (`exception_priority_tie`); unknown-условие не false; истёкшие/будущие исключения не применяются; чужие `rule_set_ref`/кампании/категории отсекаются;
- `eligible` = проверяемые условия выполнены, не юридическая гарантия зачисления.

## 4. Контракт времени

- период действия — полуоткрытый `[from, to)`; `from=to` — пустой валидный; `from>to` — ошибка; unknown ≠ infinity; open только явно `open_start/open_end`;
- `observed_at`, `recorded_at`, `decided_at`, `published_at`, `retracted_at` — раздельные timezone-aware события; `known_at` использует только `recorded_at` (без fallback на observation/creation);
- `bitemporal_value_at(valid_at, known_at)` возвращает значение на дату действия согласно знанию на дату знания; ретро-исправление добавляет версию, не мутируя прошлое/статус.

## 5. Контракт идентичности

- ID внутренний; внешний ID — scoped; сходство имени/кода/метода создаёт только `proposed`; `confirmed` требует и evidence, и decision;
- merge/split/unmerge/rename/recode/transfer валидируются (missing/self/type/duplicate/already merged/already split/цикл); unmerge сохраняет последующие правки target и восстанавливает поглощённый снимок/связи; повторный unmerge/split отклоняется;
- dedupe наблюдений не удаляет противоречащие значения и неполные записи; одинаковый технический локатор не означает одинаковое содержание.

## 6. Контракт неизвестности

`unknown/not_stated/not_applicable/contradictory/unverified/extraction_failed/withheld` — явные статусы; `known 0`/`known false` — значения; epistemic wrapper разрешён для обязательного reference-свойства (например, `assessment_forms` в реальных учебных планах, где форма контроля не указана) и не подменяется выдуманной связью; при этом согласованность property/relation (`INV-REF-001`) сохраняется для известных значений.

## 7. Границы Stage 02.1

Здесь нет окончательной SQL-схемы/миграций/физического JSONB/индексов/очередей/векторного поиска/RBAC/RLS. Stage 03 — логическая архитектура, Stage 04 — экспериментальная проверка, Stage 05 — физическая реализация и миграция.
