# Темпоральная модель (бивременность)

> Компонент-контракт `MOD-TEMPORAL`; `temporal_policy` каждого из 101 компонентов в `logical-model.json`; контракт `contracts/temporal-query.json`; инварианты `INV-TMP-001…003`, `INV-PUB-001/002`; гипотезы H04.1 (IMPLEMENT), H04.2 (IMPLEMENT), H03.1/H03.2 (IMPLEMENT), H17.1 (REJECT); ADR-015, ADR-019.

## 1. Различаемые времена

| Время | Поле/тип | Вопрос |
|---|---|---|
| Период действия (valid time) | `valid_from`/`valid_to` (DateInterval, полуоткрытый `[from,to)`) + `valid_from_open`/`valid_to_open` | Когда значение/отношение/связь действовали? |
| Наблюдение источником | `observed_at` / `fetched_at` / `published_at` источника (timezone-aware) | Когда источник наблюдал/опубликовал? |
| Получение/регистрация (knowledge/system time) | `recorded_at` (timezone-aware) | Что Андромеда знала на дату K? |
| Редакционное решение | `decided_at` | Когда принято решение? |
| Публикация/отзыв | `published_at` / `retracted_at` | Что опубликовано на дату P? Когда отозвано? |
| Время вычисления производного | `computed_at` | Когда пересчитано производное? |

**Запрещено:** подменять отсутствующее `recorded_at` временем `observed_at`, `created_at`, `published_at`; трактовать NULL-границу как бесконечность; округлять событийные метки до дня. `known_at()` использует только `recorded_at`.

## 2. Контракт интервалов

- Полуоткрытый `[valid_from, valid_to)`: начало включительно, окончание исключительно.
- `valid_from == valid_to` — валидный **пустой** интервал (никогда не активен), не ошибка.
- `valid_from > valid_to` — `INVALID_INTERVAL`/ошибка.
- Неизвестная граница (NULL без явного open-флага) — `unknown`, **не** бесконечность; явная открытая граница — только `open_start/open_end` (`valid_from_open=true`/`valid_to_open=true`); open-флаг при наличии значения запрещён.
- Событийные времена — timezone-aware `timestamptz` (даты действия — `date`); порядок в пределах дня сохраняется.

## 3. Политики по компонентам (селективная бивременность)

| Режим `temporal_policy.mode` | Компоненты (примеры) | История | Valid time | Knowledge time | Исправление/удаление |
|---|---|---|---|---:|---|
| `bitemporal_fact` | `adm.seat_allocation`, `adm.allocation_relation`, `adm.tuition_statement`, `adm.admission_statistic`, `adm.requirement_fact`, `adm.requirement_rule_set`? (versioned), `core.org_relation` (valid_time_fact), `core.entity_designation`, `idn.external_identifier`, `idn.identity_match`, `prv.claim`, `prv.accepted_fact`, `prv.contradiction`, `cls.classification_result`, `ext.typed_extension_value` | да, immutable versions | да | да (`recorded_at`) | append version + `supersedes_ref`; старые версии/статусы сохраняются; no delete |
| `valid_time_fact` | `core.org_relation`, `core.joint_agreement`, `prg.program_relation`, `adm.rule_exception`, `adm.offering_pool_participation`, `cur.cohort`, `car.promotion`, `gov.permission_grant`, `ext.extension_relation` | да | да | через recorded_at/решение | новая версия/утверждение; no delete |
| `versioned_definition` | `adm.requirement_rule_set`, `cur.curriculum_revision`, `cls.taxonomy_version`, `prv.document_edition`, `prv.source_priority_policy`, `pub.release`, `car.recommendation_algorithm`, `ext.extension_definition`, `ext.vocabulary`, `gov.retention_policy` | да | период версии | публикация/recorded_at | новая версия; published immutable; archive only |
| `event_log` | `adm.campaign_stage`, `cls.classification_run`, `cls.classification_review`, `prv.observation`, `prv.evidence_link`, `prv.document_fragment`, `idn.identity_change`, `gov.editorial_review`, `gov.editorial_decision`, `pub.release_activation`, `pub.publication_event`, `car.test_attempt`, `gov.analytics_event`, `car.saved_result_event`, `gov.proposal_event` | да | время события | `recorded_at` | append-only; пометка статуса/ретракция событием; no update/delete |
| `master_data` | `core.organization`, `core.org_unit`, `core.campus`, `prg.direction`, `prg.program`, `prg.implementation`, `adm.campaign`, `adm.offering`, `adm.competition_pool`, `adm.entrance_exam`, `cur.discipline`, `cls.taxonomy`, `prv.source`, `prv.document`, `car.career_test`, `gov.actor` | да (через revision/designation/relations) | где требуется атрибутом/периодом | recorded_at | новые версии/атрибуты; стабильный ID; no delete |
| `derived_snapshot` | `adm.seat_aggregate`, `adm.requirement_evaluation`, `cur.individual_trajectory`, `prv.resolution_task`, `car.test_result`, `car.recommendation`, `search.search_document`, `search.embedding`, `gov.analytics_metric` | нет/пересобираемо | снимок/as_of | computed_at | пересчёт из канонических входов; purge/rebuild; не источник истины |
| `workflow_state` | `gov.editorial_proposal`, `gov.proposal_revision` | да | переходы статуса | recorded_at/decided_at | append revision/event + CAS; no delete |
| `operational_control` | `ing.ingestion_run`, `ing.idempotency_record` | да | время запуска/команды | recorded_at | immutable run/receipt; retention policy |
| `personal_snapshot` | `car.saved_result` | да (события/аудит) | срок действия/expiry | created_at/revoked_at | payload неизменяем, статус событиями; retention delete payload + tombstone |
| `static_reference` | `ext.vocabulary_value` | версии справочника | период значения | recorded_at | новая версия; old refs pinned |
| `deferred_no_storage` | `deferred.event` (EVT-001) | нет | нет | нет | не инстанцируется до ADR |

> Точный список и параметры для каждого компонента — `logical-model.json` (`components[].temporal_policy`), не только таблица выше.

## 4. Запросы (контракт `temporal-query`)

1. **`value_at(V)`** — что действовало на дату V (текущий принятый взгляд; superseded/retracted/draft исключаются; пересечение разных accepted-значений → `contradictory`; неизвестный период → `unknown`, причина `valid_period_unknown`).
2. **`known_at(K)`** — что было известно Андромеде на K: только `recorded_at <= K`; отсутствие `recorded_at` не заменяется наблюдением/созданием.
3. **`published_at(P)`** — что опубликовано на дату P: события `published_at <= P`, исключая отозванные `retracted_at <= P`; `retracted` без времени отзыва не считается активной публикацией; выпуск — через активации/манифест.
4. **`bitemporal_value_at(V, K)`** — что считалось действующим на V согласно знаниям на K: версии с `recorded_at <= K`, действующие на V, с учётом `supersedes`/`retracted_at`, без fallback на `observed_at`.
5. **`history()`** — все версии в детерминированном порядке, включая статусы/решения/контекст.
6. **`retro_correct(records, correction)`** — добавляет новую версию с `recorded_at` и `supersedes_ref`, **не изменяя** старую запись/её статус; отмена решения — новое решение.

**Пример D2:** 1 января известно 500 000; 10 сентября получено ретро-исправление: с 1 января правильно 520 000. Для V=1 марта: при K=1 июня — 500 000; при K=1 октября — 520 000. Оба ответа воспроизводятся из сохранённых версий.

## 5. Ретроспективные исправления и конфликты

- **Ретро-исправление:** новая версия/утверждение с новым `recorded_at`, `supersedes_ref`, решением/основанием; previous values/status/knowledge context сохраняются; запрос на прошлую дату знания возвращает прежнее значение, на новую — новое.
- **Будущее изменение:** `valid_from` в будущем при `recorded_at` сейчас; до даты действия `value_at` возвращает старое, после — новое; знание о будущем изменении не делает его действующим раньше срока.
- **Конфликтующие интервалы/одновременные исправления:** два принятых разных значения на одну дату → `contradictory` (не выбор по порядку); конкурирующие исправления — оптимистическая проверка версии/CAS/транзакционная сериализация по сущности; победившее фиксируется решением/порядком знания (`recorded_at`), проигравшее не удаляется; неопределённость сохраняется как conflict.
- **Неизвестные границы:** NULL без open-флага → unknown; запросы не считают unknown бесконечностью; миграция NULL-периодов (340 тарифов, 940 пулов, статистики, 12 таблиц) — Stage 04/05 с явной разметкой.

## 6. Проверки

- Stage 02: `test_temporal_identity.py` D1–D7, property/metamorphic (`test_known_time_never_falls_back_to_observed`), mutation M11/M12 killed; 334 passed.
- Stage 03.1: guard `validate_interval`/`boundary_state`/`_period_contains`/`bitemporal_value_at`/`value_at`/`known_at`/`published_at`/`history`/`retro_correct`/`validate_event_ordering` согласованы со Stage 02 `temporal_identity.py`; 14 тестов `tests/test_temporal_semantics.py` (unknown≠∞, explicit open vs implicit unknown, half-open/empty, status_history/retraction/supersedes/partial correction/future change, canonical value equality, timezone, same-day); mutation M09/M10/M19/M21/M22 killed; PG16.12 prototype T02/T06 (`assertion_covers` tri-state, `bitemporal_value`; unknown period не становится active/infinity; reversed/known-with-null rejected; 18/18 checks). Validator temporal/history checks (`MISSING_TEMPORAL_POLICY`, `MISSING_HISTORY_POLICY`).
- Ограничения: физические bitemporal-индексы/триггеры/объёмы — Stage 05; Stage 04 должен проверить реальные объёмы/WAL/производительность (H04.1 замерен на 1000 фактах/100 выпусках, не на промышленном объёме); Stage03.1 smoke выполнен на изолированном PostgreSQL 16.12 (18/18), historical PG16.12 smoke сохранён отдельно; production parity/нагрузка не подтверждены.


## 7. Stage 03.1 — исправление Defect A

- `logical_guards._period_contains` больше не трактует NULL-границу/unknown период как бесконечность: возвращает tri-state `True/False/None`; definite containment только при известных границах или явном `open_start/open_end`.
- `bitemporal_value_at` возвращает объект `{status, value, candidates, reason, assertions, knowledge_unknown_ids}` как Stage 02 reference: unknown период → `unknown/valid_period_unknown`; отсутствие `recorded_at` → `knowledge_unknown_ids`, без fallback на observed_at; retraction/supersedes/status_history учитываются на `known_at`; future change с recorded_at сейчас не отменяет старое значение до `valid_from`.
- SQL prototype: `proto.assertion_covers` (tri-state) и `proto.bitemporal_value`; CHECK запрещает open-флаг при значении; unknown период (`period_unknown`) не выбирается как active; PG16 T02 проверяет 500000/520000/unknown/boundaries/open/unknown-period/receipt.
- Контракт `temporal-query` v1.1.0 и `contracts/README.md` синхронизированы; Stage 02 `temporal_identity.py`/D1–D7 и 334 regression не изменялись.
