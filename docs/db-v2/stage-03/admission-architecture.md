# Архитектура приёмных мест и правил поступления

> Компоненты: `adm.competition_pool`, `adm.offering`, `adm.offering_pool_participation`, `adm.seat_allocation` (ADM-008), `adm.allocation_relation` (ADM-009), `adm.seat_aggregate` (ADM-010, derived), `adm.requirement_rule_set/node`, `adm.rule_exception`, `adm.achievement_rule`, `adm.requirement_fact`, `adm.requirement_evaluation` (derived), `adm.tuition_statement`, `adm.admission_statistic`; контракты `contracts/seat-aggregation.json`, `contracts/requirement-evaluation.json`; нормативная семантика Stage 02 `place_aggregation.py` (`seat-aggregation-v2`), `requirement_engine.py`; инварианты `INV-ADM-001…007`, `INV-UNC-001/002`, `INV-TMP-001…003`.

## 1. Разделение понятий

```
Campaign (ADM-001) → Stage (ADM-002)
  → Offering (ADM-003, campaign position) ↔ Participation (ADM-020) ↔ CompetitionPool (ADM-007, contest conditions)
  → SeatAllocation (ADM-008 typed assertion: quantity + seat_semantics + scope/context/period/evidence/status)
      → AllocationRelation (ADM-009): disjoint/partial/subset/equal/unknown + direction/period/status
      → SeatAggregate (ADM-010, derived snapshot): query_kind + context + targets + status/bounds/completeness/rule_version
  → RequirementRuleSet (ADM-012) → RequirementNode (ADM-013) + RuleException (ADM-014) + AchievementRule (ADM-015)
      → RequirementFact (ADM-016) → RequirementEvaluation (ADM-017, derived)
  → TuitionStatement (ADM-018), AdmissionStatistic (ADM-019)
```

- **Пул** — условия конкурса; **предложение** — позиция кампании; **участие** (`ADM-020`) — many-to-many без количества мест; **распределение** (`ADM-008`) — типизированное утверждение о количестве/неизвестности для явной области; повтор участия не меняет вместимость.
- **Оси контекста раздельны:** `campaign_ref`, `stage_ref`, `organization_ref`, `level_ref`, `study_form`, `funding_type_ref`, `quota_type_ref`, `basis_ref`, `as_of`. Смешение кампаний/форм/фильтров без явного выбора запрещено.

## 2. `adm.seat_allocation` (ADM-008) — логическая структура

Обязательные атрибуты:
- `id` (opaque PK), `seat_semantics` ∈ {pool_capacity, dedicated_allocation, quota_component, observed_enrollment, aggregate_total, unknown}; `quantity_semantics` ∈ {official_asserted, computed, aggregated, quota_component, total} (не подменяет seat_semantics);
- `quantity` — целое ≥0 **или** явный epistemic status (`unknown/not_stated/not_applicable/withheld`); 0 — известный ноль; NULL не является unknown (CHECK value_status ↔ quantity);
- `distribution_kind` ∈ {independent, shared_pool, child_allocation, joint_competition, intersecting, unknown, aggregate};
- `target_scope_type` ∈ {pool, offering, direction, program, program_implementation, campaign, organization}; `target_refs` typed collection ≥1 (предмет утверждения); `beneficiary_refs` typed collection ≥0 (получатели общего пула; отсутствие — not_stated);
- `campaign_ref` NOT NULL; `parent_allocation_ref` (включение child⊆parent, но не доказывает непересечение детей); `overlap_group_ref`; `funding_type_ref`, `quota_type_ref`, `basis_ref`; `valid_period` (+ explicit unknown/open flags); `observed_at`, `recorded_at`, `supersedes_ref`, `retracted_at`; `status` ∈ draft/accepted/disputed/cancelled/superseded; `evidence_refs`/`decision_ref`.
- **Идемпотентность/конфликт:** одинаковый ID с полностью совпадающим каноническим semantic payload — дедупликация; любое расхождение (количество, семантика, область, кампания, финансирование, квота, период, родитель, статус, источник) → `conflict`, независимо от порядка входа.

## 3. Отношения распределений `adm.allocation_relation` (ADM-009)

- `allocation_a_ref <> allocation_b_ref`; `overlap_kind` ∈ {disjoint, partial, subset, equal, unknown}; `subset_direction` ∈ {a_subset_b, b_subset_a} обязателен для subset и не выводится из размера; `basis`, `evidence_refs`, `valid_period`, `status accepted/disputed/retracted`.
- Отсутствие записи отношения = **неизвестное** отношение, не `disjoint`. `disjoint` доказывает непересечение только конкретной пары; отсутствие общих `target_refs` ничего не доказывает.
- `equal` с разными известными количествами → conflict; `|A|>|B|` при A⊆B → conflict; цикл A⊆B⊆A → равенство (разные количества → conflict); противоречащие принятые отношения (disjoint + equal/subset/partial) → conflict; порядок входа не влияет; отношение с неизвестным периодом не доказывает disjoint.

## 4. Единый эталонный агрегатор и `query_kind`

- **`query_kind` обязателен** (нет default): `pool_capacity`, `accessible_competition_capacity`, `dedicated_allocation`, `sum_dedicated_allocations`, `aggregate_capacity`, `observed_enrollment`, `single_allocation`; отсутствующее/пустое/нестроковое/неподдерживаемое значение → `AllocationInputError` (не скрытый `aggregate_capacity`).
- **`query_context`:** `campaign_ref` известный непустой и `as_of` корректная ISO-дата обязательны; отсутствие/неизвестность → `invalid_context` (`missing_query_context:<dim>`, `unknown_query_context:<dim>`); некорректная дата → `invalid_query_context:as_of`; неизвестный wrapper любого фильтра → `invalid_context`; неоднозначное scope-измерение без фильтра → `invalid_context` (`ambiguous_context:<dim>`).
- **Условия `exact` (все обязательны, семантика Stage 02 §2):** (1) явный `query_kind`, непустые цели; (2) полный известный контекст; (3) каждое включённое распределение accepted, с известным периодом/кампанией/совпадающими измерениями контекста; (4) scope-измерения без фильтра не имеют >1 известного значения; фильтры финансирования/квоты/основания применяются, если заданы, иначе объединение осей только при доказанной set-структуре; (5) `union_completeness=complete` (все максимальные множества попарно disjoint/equal/subset с известными количествами, без uncertain_scope/противоречий/конфликтов ID); (6) `coverage_completeness=complete`, `missing_targets=[]` — каждая цель покрыта.
- **Раздельные полноты:** `union_completeness` (полнота объединения известных распределений) ≠ `coverage_completeness` (полнота покрытия запрошенных целей). `completeness=complete` только когда обе полны. Пример AP-26: A=60, B отсутствует → `sum_dedicated_allocations(A,B)` = `partial_lower_bound` lower=60 value=null, union complete, coverage partial, `missing_targets=[B]`, reason `incomplete_target_coverage` — не `exact=60`.
- **Статусы:** exact / partial_lower_bound / indeterminate / conflict / unknown / not_applicable / invalid_context; `value` только для exact; `lower_bound`/`upper_bound` обоснованы; `included_allocations`/`excluded_allocations` с причинами; `rule_version='seat-aggregation-v2'`.
- **Полнота знания обо всех распределениях внутри выбранной цели:** один известный allocation не доказывает отсутствия других. Архитектурное решение: полнота источника/среза подтверждается контрактом сбора/официальным полным реестром (фиксируется в входном контракте и проверке `union_completeness`); без подтверждённой полноты агрегатор возвращает `indeterminate`/`partial_lower_bound`; суммы по неполному набору не выдаются за полный результат.
- **Единый контракт для API:** серверный API/UI обязаны вызывать эталонный агрегатор и возвращать `query_kind`, `context`, `completeness`, `bounds`, `included/excluded`, `reasons`; клиенты не реализуют независимые формулы (P-04/P-25). `adm.seat_aggregate` сохранённый снимок проверяется тем же контрактом (правило и поля); кэш допустим только при совпадении входных digest/версии.
- **Реальные данные МГТУ:** 940 пулов/2571 связей; 890 per-pool exact (32 нулевых), 50 indeterminate, 127 offerings all-pools indeterminate (нет доказанных отношений), `7356` — сумма вместимостей пулов, не доказанная общая вместимость; наивное соединение `10758` невалидно. `adm.offering_pool_participation` не содержит `places`.

## 5. Логический контракт API мест (будущие клиенты)

Ответ на запрос мест содержит:
```json
{
  "query_kind": "<required>",
  "targets": ["..."],
  "context": {"campaign_ref": "...", "as_of": "YYYY-MM-DD", "stage_ref": "...", "organization_ref": "...", "level_ref": "...", "study_form": "...", "funding_type_ref": "...", "quota_type_ref": "...", "basis_ref": "..."},
  "aggregation_status": "exact|partial_lower_bound|indeterminate|conflict|unknown|not_applicable|invalid_context",
  "value": 100,
  "lower_bound": null,
  "upper_bound": null,
  "completeness": "complete|known_subset|unknown|not_applicable|conflict|invalid_context",
  "union_completeness": "complete|partial|unknown|conflict|...",
  "coverage_completeness": "complete|partial|unknown|...",
  "covered_targets": ["..."],
  "missing_targets": [],
  "included_allocations": ["..."],
  "excluded_allocations": [{"ref": "...", "reason": "..."}],
  "reasons": [],
  "rule_version": "seat-aggregation-v2"
}
```
Ответ без `query_kind`/семантики не является ответом о количестве мест. Для `dedicated_allocation` при отсутствии dedicated-распределения — `unknown` (`dedicated_distribution_not_stated`), не 0 и не вместимость пула.

## 6. Правила поступления

- **`adm.requirement_rule_set` (ADM-012):** `campaign_ref`, `organization_ref`, `applicant_category_ref`, `scope_refs`, `valid_period`, `version_label`, один `root_node_ref`, `source_document_ref`, `status` draft/published/retired/withdrawn; опубликованная версия неизменяема; старый результат воспроизводится по старой версии.
- **`adm.requirement_node` (ADM-013):** `node_kind` operator/exam/achievement; для operator — `operator` AND/OR/AT_LEAST, `min_count` (1≤min_count≤children для AT_LEAST), уникальные `ordinal` среди siblings; для exam — `exam_ref` + `minimum_score`; для achievement — `achievement_rule_ref`; один корень, parent в том же rule_set, без циклов; shape CHECK; неизменяемость после публикации.
- **`adm.rule_exception` (ADM-014):** `exception_kind` waive/replace/lower_minimum/add_condition/other; `target_scope` node/subtree/rule_set; `target_node_ref`; `applicant_category_ref`; `applicability_condition` (применимость исключения) **отделён** от `added_condition_expression` (добавляемое условие для add_condition); `priority`; `source_ref`; `valid_period`; `status`.
- **Композиция (Stage 02 ADR-012, `requirement_engine.py`):** совместимые исключения применяются вместе (waive X + add_condition Y; waive разных узлов; lower разных узлов; одинаковые waive/replace); конфликт — только несовместимые эффекты на один узел/область (replace+lower, replace+waive, waive+lower, разные значения lower/replacement); priority разрешает только конкретный конфликт; равный приоритет → `indeterminate` (`exception_priority_tie`); unknown-применимость независимого исключения → indeterminate, unknown ≠ false; истёкшие/будущие/чужие rule_set/campaign/category отсекаются; `add_condition` объединяется через AND; условия строго трёхзначные; `eligible` — выполнение проверяемых условий, не юридическая гарантия.
- **Факты/результаты:** `adm.requirement_fact` — обезличенный subject_ref, rule_set_ref/condition_node_ref/fact_status (satisfied/not_satisfied/unknown/not_applicable)/value/observed_at/evidence_refs; `adm.requirement_evaluation` — derived: rule_set_ref/facts_refs/result_status/applied_exceptions/explanation/computed_at/algorithm_version; пересчитывается, не источник истины.
- **DSL:** отдельный универсальный Rule DSL не вводится; грамматика ограничена типизированным деревом и структурированными выражениями условий; произвольный код из входных правил не исполняется; вычислительная сложность ограничена размером дерева/исключений (проверка формы и отсутствие циклов до публикации).
- **Новые семантики** (например, новые операторы/виды исключений) требуют нового ADR/теста; Stage 02 семантика не ослабляется.

## 7. Стоимость и статистика

- **`adm.tuition_statement` (ADM-018):** `Money(amount, currency)` + `academic_year` + `subject_scope` + форма/кампус + `valid_period` + `observed_at/recorded_at` + `status` + `evidence_refs`; unknown/not_stated/withheld ≠ 0; конфликтующие официальные значения сохраняются как отдельные claims, не перезаписываются; принятое значение — через decision/policy + `prv.accepted_fact` receipt; bitemporal.
- **`adm.admission_statistic` (ADM-019):** наблюдение с годом/этапом/конкурсом/финансированием/видом score/значением/`admitted_count`/`snapshot_date`/source; score NULL ≠ 0; годы/этапы не смешиваются; исправление — новая версия/наблюдение.

## 8. Проверки и ограничения

- Stage 02: 334 tests passed; 33 fixture cases/57 queries AP-01…AP-29; regeneration/aggregate validator; real BMSTU conversion; mutation 35/35 killed.
- Stage 03: contract `seat-aggregation`/`requirement-evaluation`; guard tests; PG prototype T06 (seat structural checks: query_kind NOT NULL, seat_semantics CHECK, subset direction, exact requires complete context/coverage; AP-01b/AP-26 reference aggregator outputs match); mutation M01–M06, M19/M20 killed; regression imports Stage 02 aggregator and verifies 57 queries.
- Ограничения: 50 NULL pools/80 quota conflicts/104 pool evidence gaps требуют Stage 04/05; `sum_dedicated` для трёх и более множеств консервативен; реальные совместные программы не проверены; P-04/P-25 закрываются только реализацией API/UI Stage 05/06; P-04 остаётся риском для внешних потребителей сырого API до перехода на контракт.


## 9. Stage 03.1 — formal corpus completeness proof vs `seat-aggregation-v3` (Defect C)

`adm.seat_aggregate` остаётся производным снимком; `exact` в `seat-aggregation-v3` теперь требует формального доказательства полноты корпуса `prv.completeness_proof` (scope campaign_ref/target_refs/as_of, source_ref, document_edition_ref, corpus_ref, corpus_checksum SHA-256, method/method_version, явные exclusions с reason/decision_ref, review_ref/reviewed_at, decision_ref, confirmed_at, invalidation_policy, valid_until/invalidated_at, superseded_by_ref, contradiction_refs, missing_targets, reason). Семь статусов (`complete/partial/unknown/contradictory/expired/superseded/not_applicable`) — только `complete` + fresh + reviewed + совпадение scope/checksum/digest разрешает exact; partial/unknown/contradictory/expired/superseded/not_applicable блокируют exact. `completeness_proof_digest` — SHA-256 канонического доказательства; `corpus_checksum` результата обязан совпасть с proof. Инвалидизация/замена — новая запись/ссылка, не перезапись; DELETE запрещён. `seat-aggregation-v2`, `place_aggregation.py` и AP-01…AP-29 не изменялись и остаются воспроизводимыми как legacy; v3 — нормативный Stage 03.1. Детали: `completeness-contract.md`, `ADR/ADR-028-completeness-proof-seat-v3.md`, `tests/test_completeness.py` (14+ кейсов), PG16 T06/T18.
