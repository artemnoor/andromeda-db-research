# Логическая архитектура Андромеды DB 2.0

> Stage 03, ветка `db-v2/stage-03-logical-architecture`, база Stage 02 `57d023dcbe33d27999d93624cdde00a0b5060d3e`, продукт `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, схема `d1f4c7a92b60`). Машинная истина — `logical-model.json` + `logical-model.schema.json`; производные — CSV/Mermaid. Документ объясняет решения, не заменяя машинную модель.

## 1. Вход и quality gate

| Проверка | Результат | Доказательство |
|---|---|---|
| Соответствие файлов Stage 02 принятому коммиту | clean clone, HEAD `57d023d`; Stage 02 не изменялся | `git status`/`checksums.sha256` |
| `validation/validate_model.py` Stage 02 | `issues: 0`, counts 96/671/190/50/66/31/54 | `raw-results/stage02-model-validation-rerun.txt` |
| checksums Stage 02 | 0 errors | `raw-results/stage02-checksums-verify.txt` |
| pytest Stage 02 (product checkout + university docs) | **334 passed / 0 failed / 0 skipped** | `raw-results/stage02-quality-gate-pytest-raw.txt`, `raw-results/stage02-quality-gate-pytest.xml` |
| Историческое замечание внешнего аудитора | `stage-02/raw-results/test-summary.json` заявляет 334, а `pytest.txt` содержит старый прогон 311; исторические файлы **не изменялись**, новый прогон сохранён в Stage 03 | `stage-02/raw-results/pytest.txt`; `raw-results/stage02-quality-gate-pytest-raw.txt` |
| Семантические противоречия Stage 02 | критических не обнаружено; Stage 02 29 контрпримеров/334 теста/20 мутаций прошли | `FINAL_REVIEW.md`, `GO-NO-GO.md` Stage 02 |

## 2. Слои и владение данными

```
Канонические типизированные данные (core/prg/adm/cur/cls + справочники)
        ▲ принимаются через решение/политику
Provenance-цепочка (source → artifact → document → edition → fragment → observation → claim → evidence → contradiction → accepted_fact receipt)
        ▲ создаются из
Ingestion (runs, идемпотентность, quarantine/review)      Identity Resolution (scoped IDs, candidates, обратимые изменения)
        │
Управляющие данные (Editorial proposal/revision/review/decision; Access actors/roles/grants/retention; Extensions registry)
        │ публикуются только через
Publication (immutable local revisions + release manifest/digest → atomic activation → publication/retraction events + outbox)
        │ порождают/инвалидируют
Производные представления (search documents + prepared E5 embeddings, projections, aggregates, analytics metrics, recommendations)
        │
Внешние/опциональные контуры (saved results opaque token, analytics events, promotion, educational resources, deferred EVT)
```

**Правила владения:**
- У каждого предметного понятия ровно один канонический владелец (компонент/модуль) — проверяется валидатором (`CONFLICTING_CANONICAL_OWNER`, `CONFLICTING_ATTRIBUTE_OWNER`).
- `prv.accepted_fact` — квитанция принятия, а не второй владелец значения: она ссылается на `canonical_target_ref` + `value_digest` и хранит основание/решение/период. Значение живёт один раз в типизированном доменном компоненте.
- Производные компоненты (9) не входят в канонический release manifest; их политика публикации — `derived_not_canonical`/`analytics_not_release`.
- `MOD-TEMPORAL` не владеет отдельной таблицей: это сквозной контракт времени, применяемый к компонентам согласно их `temporal_policy`.

## 3. Состав логической модели

`counts` из `logical-model.json`: **16 модулей, 101 логический компонент, 207 логических отношений** (190 строк `LREL-001…LREL-190`, соответствующих всем 190 `REL-*` Stage 02, + 17 механизмов `LREL-X01…X18` без X02 (включая X16–X18 для validation/completeness proof)), **671** предметный атрибут (1202 строк `logical-attributes.csv` вместе с техническими), **96** концептуальных понятий, **50** инвариантов, **66** требований, **31** свидетельство, **54** жизненных цикла.

| Класс компонентов | Кол-во | Примеры |
|---|---:|---|
| canonical | 45 | `core.organization`, `prg.program`, `adm.competition_pool`, `cur.discipline`, `cls.taxonomy`, `prv.source`, `pub.release`, `car.saved_result` |
| assertion | 14 | `adm.seat_allocation`, `adm.allocation_relation`, `adm.tuition_statement`, `core.entity_designation`, `prv.claim`, `idn.identity_match`, `cls.classification_result` |
| relationship | 4 | `core.org_relation`, `core.joint_agreement`, `prg.program_relation`, `adm.offering_pool_participation` |
| dictionary | 7 | `ext.vocabulary_value` (8 concepts), `prg.classifier_entry`, `adm.entrance_exam`, `cls.taxonomy_category`, `gov.role`, `gov.permission` |
| event | 11 | `adm.campaign_stage`, `cls.classification_run`, `cls.classification_review`, `idn.identity_change`, `gov.editorial_review`, `gov.editorial_decision`, `pub.release_activation`, `pub.publication_event`, `car.test_attempt`, `car.saved_result_event` |
| observation | 2 | `prv.observation`, `adm.admission_statistic` |
| optional | 5 | `prg.profile`, `cur.educational_resource`, `car.promotion`, `car.promotion_rule`, `gov.analytics_event` |
| derived | 9 | `adm.seat_aggregate`, `adm.requirement_evaluation`, `cur.individual_trajectory`, `prv.resolution_task`, `car.test_result`, `car.recommendation`, `search.search_document`, `search.embedding`, `gov.analytics_metric` |
| operational | 3 | `ing.ingestion_run`, `ing.idempotency_record`, `gov.proposal_event` |
| deferred | 1 | `deferred.event` (EVT-001) |

> Примечание: `prv.observation` отнесён к классу `observation`, а `gov.proposal_event` — к `operational`; в таблице выше event/observation/operational указаны по фактическому `component_class` из `logical-model.json`, поэтому сумма по строкам — 101.

**Почему не 96 таблиц:** 8 словарных VALUE_OBJECT-понятий (`ORG-004`, `PRG-001`, `ADM-004/005/006/021`, `CUR-008`, `EXT-002`) используют один типизированный механизм `ext.vocabulary_value` с разделением по `vocabulary_ref`; `CAR-004` вложен в `car.test_question` как типизированная коллекция `AnswerOption`; 13 VALUE_OBJECT в основном представлены справочниками/вложенными значениями; 7 DERIVED — производные представления; 11 компонентов добавлены как необходимые механизмы (ingestion runs/idempotency, manifest entries, permission grant, typed extension value/relation, review history, saved result audit, audit events). Это не физические таблицы; окончательная DDL — Stage 05.

## 4. Логические модули и границы

Подробно — `component-matrix.csv`. Все модули работают в одном PostgreSQL и модульном backend; границы — владение данными и контракты, не сетевые сервисы.

- **Academic Core** — организации, подразделения, кампусы, типизированные организационные отношения, соглашения, классификаторы, направления, программы, профили, реализации, отношения программ.
- **Admission** — кампании, предложения, пулы, типизированные распределения/отношения/агрегат мест, деревья требований/исключения, факты/оценки, стоимость, статистика, участие в пулах.
- **Curriculum** — планы, неизменяемые редакции, когорты, блоки, дисциплины/содержание, экземпляры, формы контроля, группы выбора, производные траектории, опциональные ресурсы.
- **Classification** — две независимые таксономии/версии/категории, запуски, неизменяемые результаты, отдельные проверки/решения.
- **Provenance** — источник→артефакт→документ→редакция→фрагмент→наблюдение→утверждение→свидетельство→противоречие→принятый факт (квитанция), политика приоритета, очередь разрешения.
- **Identity Resolution** — scoped внешние идентификаторы, кандидаты/подтверждения, обратимые изменения идентичности, защита от циклов и потери связей.
- **Temporal History** — сквозной контракт valid/knowledge/observation/decision/publication времени, полуоткрытых интервалов, unknown≠infinity, ретро-исправлений; не владеет отдельными таблицами.
- **Ingestion** — запуски acquisition/extraction, идемпотентность, сохранение сырья, quarantine/review (через observation status + resolution task), адаптеры/версии.
- **Editorial Workflow** — предложения, ревизии, проверки, решения, события переходов; оптимистическая конcurrency, аудит, отделение решения от публикации.
- **Publication** — локальные ревизии, неизменяемый release + manifest entries + digest, проверка, атомарная активация, события публикации/отзыва, outbox.
- **Recommendation** — тесты/версии/вопросы/варианты/прохождения/производные результаты, алгоритмы, рекомендации, опциональное продвижение с раскрытием.
- **Saved Results** — неизменяемый персональный снимок по opaque token hash, server-side digest, версии/политика/refs, revoke/expire/delete и аудит.
- **Search** — производные поисковые документы и подготовленные E5-векторы, версия/доступ/актуальность, отказ при недостаточности доказательств.
- **Analytics** — опциональные обезличенные события/сессии/показатели, отделённые от академических фактов и release manifest.
- **Access Control** — субъекты, роли, права, grant-области, retention/revocation политики, RLS/защищённые представления, протокол отзыва.
- **Extensions** — справочники/значения, реестр определений расширений, типизированные значения/отношения, отложенный EVT-контракт.

## 5. Ключевые цепочки

### 5.1 Академическое ядро и приём
`Классификатор (PRG-002) → Направление в организации (PRG-004) → Программа (PRG-005) → [Профиль (PRG-006)] → Реализация (PRG-007) → Предложение (ADM-003) → Пул (ADM-007) ↔ Участие (ADM-020, без мест) → Распределение мест (ADM-008) → Отношение (ADM-009) → Агрегат (ADM-010, производный)`.
- Код направления/локальный код не ID; одинаковые коды допустимы; `UNIQUE(code)` на программе отсутствует.
- Организационные связи — только типизированные `core.org_relation` (legal/administrative/territorial/program_participation/academic_responsibility/ownership/other); `parent_id` не используется; административный граф ацикличен в транзакции/перед выпуском.
- Совместная программа — одна `prg.program` с несколькими владельцами/ролями + `core.joint_agreement`; не дублируется по организациям.

### 5.2 Приёмные места (критический контракт)
- `adm.seat_allocation` имеет обязательные `seat_semantics`, `quantity_semantics`, `target_scope_type`, `target_refs` (typed collection ≥1), `beneficiary_refs`, `campaign_ref`, `valid_period`; количество — целое ≥0 **или** явный epistemic status (`unknown/not_stated/not_applicable/withheld`); NULL не означает unknown; 0 — известный ноль.
- `adm.allocation_relation` — отдельное утверждение между двумя ID: `disjoint/partial/subset/equal/unknown`, `subset_direction` только явно; отсутствие отношения ≠ disjoint; противоречивые отношения дают conflict.
- `adm.seat_aggregate` — производный результат `seat-aggregation-v2`: `query_kind` обязателен без default (7 значений); `query_context` требует известные `campaign_ref` + корректный `as_of`; `exact` только при полной известной области, полном объединении (`union_completeness=complete`) и полном покрытии целей (`coverage_completeness=complete`, `missing_targets=[]`); иначе `partial_lower_bound`/`indeterminate`/`conflict`/`unknown`/`not_applicable`/`invalid_context`; `value` только для `exact`.
- **Полнота знания обо всех распределениях:** наличие одного известного распределения не доказывает отсутствия других. Явное архитектурное решение: полнота источника/среза подтверждается только договорным контрактом/политикой сбора (например, полный официальный реестр/выгрузка с заявленным покрытием), фиксируется как входной контракт `query_context`/`completeness`; без подтверждённой полноты сумма известного поднабора не выдаётся за полный результат. `7356` по 940 пулам МГТУ — сумма вместимостей пулов, не доказанная общая вместимость.
- Эталонная семантика не переписана: контракт ссылается на `db-v2/stage-02/validation/place_aggregation.py`; Stage 03 guard проверяет структурные условия и регрессия прогоняет 57 запросов fixture Stage 02 (334 теста Stage 02 прошли).

### 5.3 Правила поступления
`adm.requirement_rule_set` (версия/кампания/организация/категория/период/документ/статус) → `adm.requirement_node` (AND/OR/AT_LEAST/exam/achievement, один корень, ordinals, без циклов) → `adm.rule_exception` (waive/replace/lower_minimum/add_condition; `applicability_condition` отделён от `added_condition_expression`; priority только для конфликта; valid_period/status) → `adm.requirement_fact` (трёхзначные статусы) → `adm.requirement_evaluation` (производный результат с объяснением/версией; `eligible` — не юридическая гарантия).
- Универсальный Rule DSL не вводится: поддержаны типизированное дерево + ограниченные структурированные условия; исполнение произвольного кода из входных правил запрещено; семантика — эталон `requirement_engine.py` Stage 02.

### 5.4 Учебные планы
`CUR-001 план → CUR-002 неизменяемая редакция → CUR-004 блок → CUR-007 экземпляр (семестр, Workload, credits, typed collection assessment_forms, кафедра через org_relation/ref, группа выбора, identity_status unique/ambiguous/unverified) → CUR-005 дисциплина / CUR-006 версия содержания`. Одинаковые названия не сливаются; дубликаты строк помечаются ambiguous, не склеиваются; недоступный документ не удаляет план; активная редакция неизменяема.

### 5.5 Классификация и две таксономии
- **16-групповая `bmstu-subject-domain-16` v1** — фактически используется продуктом: таблицы `subject_taxonomies/categories`, API `/api/v1/subject-taxonomies/...`, импорт/repair и Jev-классификация; ограничение `ordinal 1..16`.
- **22-областная `taxonomy-22.v1`** — отдельная таксономия в ingestion-контракте (`backend/services/ingestion/.../contracts/classification.py`) и комментарии legacy-миграции; в проверяемом продукте v1.0.1 не загружена в БД/API. Не является версией 16-групповой.
- Решение: сохранить обе как разные `cls.taxonomy` identity/версии; целевая каноническая классификация текущего каталога/планов — 16-групповая; 22-областная остаётся отдельной/legacy с явной миграционной неопределённостью. `needs_review` не становится approved без решения; 14 915/4 240 historical needs_review не переклассифицируются сейчас; повторный расчёт создаёт новый run/результаты.

### 5.6 Provenance, время, публикация, редакторский контур
Описаны в `provenance-model.md`, `temporal-model.md`, `publication-protocol.md`, `editorial-workflow.md`, `transaction-model.md`. Ключевое: значения не дублируются в universal claim store; наблюдение/утверждение/факт разделены; `prv.accepted_fact` — квитанция; `pub.release` неизменяем и воспроизводим по manifest/digest; локальные ревизии организаций + общий манифест (H09.3); активация — одна транзакция с блокировкой и outbox; читатели видят один выпуск целиком.

### 5.7 Доступ, поиск, рекомендации, аналитика, расширения
См. `access-control.md`, `search-and-projections.md`, `recommendation-architecture.md`, `analytics-architecture.md`, `extension-model.md`, `scalability-model.md`, `recovery-model.md`, `preliminary-cost-model.md`.

## 6. Контрактные решения и альтернативы (кратко)

| Решение | Рассмотренные альтернативы | Выбор и причина | ADR |
|---|---|---|---|
| Структура ядра | специализированная реляционная модель; реляционное ядро + типизированные расширения; универсальная объектная модель | реляционное типизированное ядро + управляемые справочники/расширения: сохраняет семантику/целостность, избегает EAV/универсальных таблиц | ADR-013 |
| Хранение фактов | поля сущностей; отдельные типизированные утверждения; универсальное хранилище утверждений | типизированные доменные утверждения + provenance-конверт; универсальный claim store только для ingestion-кандидатов, не для всех свойств | ADR-014, ADR-022 |
| Версионирование | полные копии выпусков; локальные ревизии; неизменяемые версии с манифестом; событийная реконструкция | локальные неизменяемые ревизии + манифест + selective bitemporal/event log; полная копия БД не нужна | ADR-015, ADR-019, ADR-030 |
| Расширяемость | изменение схемы; реестр расширений; типизированный JSONB; спец. модули; EAV | реестр типов/свойств/отношений + типизированные значения + специализированные модули; JSONB не ядро (H12.1 DEFER) | ADR-016, ADR-028/029 |
| Производные | вычисление при чтении; синхронные/асинхронные проекции; предрасчёт | полный пересчёт — эталон; release-bound производные с версией/digest/инвалидацией; только при измеримой нагрузке | ADR-017 |
| Связи | обычные FK; специализированные отношения; универсальные типизированные отношения; графовая БД | специализированные FK/associative/typed collections + рекурсивный SQL; отдельная графовая БД не нужна | ADR-018 |
| Идентичность | естественный ключ; внешний ID как PK; внутренний ID + scoped external + кандидаты/решения | внутренний ID + scoped внешние + обратимые изменения; авто-слияние запрещено | ADR-020, ADR-032 |
| Аренда/несколько вузов | отдельная БД; отдельная схема; общая модель с org scope; гибрид | общая модель с областью организации + глобальные/совместные объекты; один логический PostgreSQL | ADR-024 |
| Таксономии 16/22 | объединить; выбрать одну; сохранить обе раздельно | сохранить обе раздельные identity/версии, не смешивать; миграция Stage04/05 | ADR-025 |

Полные сравнения по критериям (семантическая корректность, целостность, расширяемость, сложность разработки/сопровождения, миграционная стоимость, производительность, воспроизводимость, аудит, безопасность, последствия ошибок) — `alternatives.md`; ADR — `ADR/`.

## 7. Трассировка и ограничения

- `requirements-traceability.csv` — 66/66; `invariant-enforcement.csv` — 50/50 (32 executable + 18 conceptual/partial; ни один не назван гарантированным сверх механизма); `problem-traceability.csv` — 29/29; `hypothesis-adoption.csv` — 48/48 (решения IMPLEMENT/CONDITIONAL/DEFER/REJECT; исходные статусы 25/13/10 сохранены); `stage04-scenarios.csv` — 42 сценария с разделением ANALYTICAL / PROTOTYPE_SMOKE / Stage04.
- `open-obligations.csv` — 24 обязательства, включая T45, S15/S16/S17/S19, полноту ИТМО/УрФУ, реальное соглашение, таксономии 16/22, 18 conceptual/partial инвариантов, production parity/backup/RPO/RTO, Directus, Playwright, миграцию классификаций.
- Ограничения: PG16.12 prototype vs production parity; smoke не является нагрузочным/промышленным испытанием; отсутствие production-доступа; внешние/человеческие решения (ранги источников, юридические сроки, T45, S19) остаются открытыми; полная физическая DDL/индексы/JSONB/RLS-политики — Stage 05 после Stage 04.


## Stage 03.1 — обновление логической модели (2026-12-16)

- `logical_model_version`: `1.1.0-stage03.1`; **16 модулей / 101 компонент / 207 отношений** (190 Stage02 + 17 механизмов; новые `LREL-X16` validation, `LREL-X17` activation validation, `LREL-X18` completeness proof), **1202 строки атрибутов** (671 предметный атрибут Stage02 без изменений + механизменные/технические).
- Новые минимальные компоненты: `prv.completeness_proof` (assertion, 7 статусов, обязательные поля scope/source/edition/corpus/checksum/method/exclusions/review/decision/confirmed_at/invalidation) и `pub.release_validation` (event, append-only, привязан к manifest_digest, passed/failed/revoked). Классы: 45 canonical, 14 assertion, 4 relationship, 7 dictionary, 11 event, 2 observation, 5 optional, 9 derived, 3 operational, 1 deferred.
- `prv.accepted_fact` — квитанция canonical_target_ref/canonical_version_ref/predicate/value_digest/value_type/schema_version/canonicalization_version; `accepted_value` помечен derived_read_only/operation input (не хранится). `adm.seat_aggregate` поддерживает `seat-aggregation-v3` с proof binding (v2 сохранён). `pub.release` — immutable content + FSM draft→validated→archived/retracted, active derived; validation/activation вынесены. `gov.permission_grant` — fail-closed typed scope/valid_period/server identity/epoch; `ext.*` — owner/applies_to/cardinality/unit/version/archive/core conflict.
- Контракты: 13 файлов, 8 обновлены до версии 1.1.0; ADR-028…033; `completeness-contract.md`, `concurrency-contract.md`, `independent-review-response.md`, `architecture-complexity-review.md`, `canonical-ownership-review.csv`, `invariant-test-coverage.csv`, `mutation-classification.csv`, `counterexamples.csv`, `defects-and-fixes.csv` D-16…D-23.
- Проверки: validator 0 issues; full pytest **167 passed**; validator negative **41 passed** (22 старых + 19 новых); mutation **35/35 killed** (15 новых M21–M35); PostgreSQL 16.12 isolated prototype **18/18 checks** (server_version=16.12); Stage02 fresh regression 334 passed/0 failed/0 skipped; production/backend/UI/Stage04/Stage05 не изменялись.
