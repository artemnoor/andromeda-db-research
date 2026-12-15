# Stage 03 — логическая архитектура данных Андромеды DB 2.0

> Ветка: `db-v2/stage-03-logical-architecture`, база — принятый Stage 02 `57d023dcbe33d27999d93624cdde00a0b5060d3e` (ветка `db-v2/stage-02-domain-model`). Продукт: `artemnoor/andromeda` `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, head `d1f4c7a92b60`). Исследование: `artemnoor/andromeda-db-research` `main` `7b8a6a3481c65674d7944c58c981c9bf53bad5ea`. Дата: 2026-12-15.
>
> **Границы:** только логическая архитектура, экспериментальные изолированные прототипы и проверки. Production-БД, backend, админ-панель и продукт не изменялись; миграции/индексы/физическая реализация/Stage 04 не выполнялись. Результаты прототипов — smoke на локальном PostgreSQL 17 (целевой продукт — PostgreSQL 16.12), не промышленная гарантия.

## 1. Что получено

- **16 логических модулей**, **99 логических компонентов** (не 99 физических таблиц: 45 canonical, 13 assertion, 4 relationship, 7 dictionary, 10 event, 2 observation, 5 optional, 9 derived, 3 operational, 1 deferred), **204 логических отношения** (190 отношений Stage 02 + 14 механизмов), 671 атрибут Stage 02 полностью спроецирован.
- **96/96** концептуальных понятий → обоснованная логическая проекция (`conceptual-to-logical.csv`); 0 неотображённых; 0 конфликтующих владельцев.
- **66/66** требований, **50/50** инвариантов (32 executable + 18 conceptual/partial с явным уровнем исполнения и остаточным риском), **29/29** публичных проблем Stage 01, **48/48** гипотез исследования, **30** обязательных сценариев Stage 04 (плюс программа экспериментов).
- Приняты ключевые механизмы: типизированное реляционное ядро + управляемые справочники/расширения; селективная бивременность; provenance-цепочка и квитанция принятия; локальные неизменяемые ревизии + общий манифест выпуска + атомарная активация; единый эталонный агрегатор мест `seat-aggregation-v2`; редакционный workflow с оптимистической проверкой; RBAC/RLS/отзыв доступа; производные поисковые документы и подготовленные E5-векторы; единый PostgreSQL и модульный backend (без микросервисов и отдельной графовой/векторной СУБД).
- **Формальные контракты:** 13 JSON-контрактов в `contracts/` (identity-resolution, ingestion, fact-acceptance, temporal-query, seat-aggregation, requirement-evaluation, editorial-change, publication, projection-rebuild, semantic-search, access-revocation, extension-registration, recovery).
- **Проверки (фактические результаты — в `raw-results/`):**
  - Quality gate Stage 02: `validate_model.py` 0 issues, checksums 0 errors, свежий pytest **334 passed / 0 failed / 0 skipped** с product checkout и university docs (исторический `stage-02/raw-results/pytest.txt` с 311 тестами не изменялся; см. `raw-results/stage02-quality-gate-pytest-raw.txt`).
  - Валидатор логической модели: **0 issues** (`raw-results/logical-model-validation.json`).
  - Негативные тесты валидатора: **22 passed** (21 намеренное повреждение + позитивный контроль; `tests/test_validator_negative.py`).
  - Исполняемые guard-тесты: **22 passed** вместе с регрессией Stage 02 (`tests/test_logical_guards.py`, `tests/test_stage02_regression.py`); полный Stage03 pytest: **44 passed** (включая negative тесты валидатора).
  - Mutation testing guard-механизмов: **20/20 killed** (`raw-results/mutation-testing/summary.json`).
  - Изолированный PostgreSQL smoke: результаты в `raw-results/prototypes/pg-smoke-results.json` (см. §4; прототип только для проверки реализуемости механизмов).

## 2. Карта артефактов

| Область | Артефакты |
|---|---|
| Обзор и состояние | `README.md`, `PROGRESS.md`, `logical-architecture.md`, `architecture-principles.md`, `alternatives.md`, `FINAL_REVIEW.md`, `acceptance.md`, `GO-NO-GO.md`, `REPRODUCE.md` |
| Машинная модель | `logical-model.json` (99 компонентов, 204 отношения, 96 проекций), `logical-model.schema.json`, `logical-entities.csv`, `logical-attributes.csv` (1086 строк: 671 предметный атрибут + технические), `logical-relationships.csv`, `conceptual-to-logical.csv`, `component-matrix.csv` |
| Диаграммы | `architecture.mmd` (модули/потоки), `logical-data-model.mmd` (ER-ядро) |
| Трассировка | `requirements-traceability.csv` (66), `invariant-enforcement.csv` (50), `problem-traceability.csv` (29), `hypothesis-adoption.csv` (48), `research-scenario-mapping.csv` (87), `open-obligations.csv` (24), `compatibility-matrix.csv` (20), `stage04-scenarios.csv` (30) |
| Профильные решения | `admission-architecture.md`, `identity-resolution.md`, `temporal-model.md`, `provenance-model.md`, `ingestion-pipeline.md`, `extension-model.md`, `publication-protocol.md`, `editorial-workflow.md`, `transaction-model.md`, `access-control.md`, `search-and-projections.md`, `classification-architecture.md`, `recommendation-architecture.md`, `analytics-architecture.md`, `scalability-model.md`, `recovery-model.md`, `preliminary-cost-model.md`, `stage04-test-plan.md`, `architecture-review.md`, `defects-and-fixes.csv` |
| ADR | `ADR/README.md`, `ADR-013…ADR-027` |
| Контракты | `contracts/README.md`, 13 JSON-контрактов |
| Валидация и тесты | `validation/` (`build_stage03.py`, `stage03_defs.py`, `validate_logical_model.py`, `logical_guards.py`, `mutation_testing.py`, `build_contracts.py`, `contracts_defs.py`, `preflight.py`, `checksums.py`), `tests/`, `fixtures/`, `raw-results/`, `evidence/` |
| Прототипы | `prototypes/pg_smoke_schema.sql`, `prototypes/pg_smoke.py`, `prototypes/README.md` (изолированный smoke, не схема продукта) |

## 3. Главные архитектурные решения

1. **PostgreSQL — каноническое хранилище; единый модульный backend.** 16 логических модулей в одном кластере; микросервисы/распределённый брокер не вводятся. Логическая модель не привязана к ORM/библиотеке.
2. **Типизированное реляционное ядро + управляемые справочники + реестр типизированных расширений.** Универсальный EAV/JSONB не используется как ядро; словари (типы подразделений, уровни, формы финансирования/квот/категорий/оснований, формы контроля, значения расширений) используют общий типизированный механизм `ext.vocabulary_value` с разделением по `vocabulary_ref`; расширения — `ext.extension_definition` + типизированные значения/отношения. H12.1 (JSONB-расширения) отложена.
3. **Утверждения и факты принадлежат типизированным доменным компонентам; provenance — отдельный слой.** `prv.observation → claim → evidence_link → contradiction → gov.editorial_decision → prv.accepted_fact`; `accepted_fact` — квитанция принятия (claim_refs/decision_ref/canonical_target_ref/value_digest), а не второй универсальный источник значений.
4. **Селективная бивременность.** Полная дорогая бивременность не применяется ко всем 99 компонентам: `bitemporal_fact` — для распределений мест, отношений распределений, стоимости, правил/фактов требований, классификаций, claims/accepted facts, внешних ID, статистики; `valid_time_fact` / `versioned_definition` / `event_log` / `derived_snapshot` / `master_data` — по потребности. Полуоткрытые интервалы `[from, to)`, unknown ≠ infinity, `known_at` только по `recorded_at`, ретро-исправление новой версией с `supersedes_ref`.
5. **Места — типизированные утверждения, а не `places` пула.** `ADM-008` (`seat_semantics`, `quantity_semantics`, `target_refs`, `beneficiary_refs`, `campaign_ref`, период), `ADM-009` (отношения), `ADM-010` (производный агрегат с обязательным `query_kind`, контекстом, раздельными `union_completeness`/`coverage_completeness`, bounds); `ADM-020` не содержит мест. Семантика Stage 02 `seat-aggregation-v2` не переписана.
6. **Идентичность:** внутренний opaque ID + scoped внешние идентификаторы + кандидат/подтверждение (evidence+decision), обратимые merge/split/unmerge/rename/recode/transfer с before/after и сохранением последующих правок; автоматическое слияние по имени/коду/близости запрещено; циклы и потеря связей предотвращаются.
7. **Локальные ревизии и выпуск:** неизменяемые версии/ревизии организаций и общих наборов → `pub.release` + `pub.release_manifest_entry` (digest) → валидация → атомарная `pub.release_activation` (один active на channel/scope) + `pub.publication_event` в той же транзакции + transactional outbox. Rollback — новая активация; полная копия БД на изменение одного вуза не требуется (H09.3).
8. **Редакционный контур:** proposal → immutable revision → review → decision → publication command; оптимистическая версия/CAS, stale отклоняется, idempotency key + canonical payload digest; S19 (5 редакторов) остаётся обязательным экспериментом Stage 04.
9. **Доступ:** RBAC (actor/role/permission/permission_grant) с областями организация/модуль/объект/операция/выпуск/статус; PostgreSQL RLS + защищённые представления/сервисные роли; отзыв атомарно повышает `authorization_version` и немедленно исключает данные из проекций/поиска/кеша/экспорта; владелец/`SECURITY DEFINER` — явный threat model.
10. **Поиск и производные:** только производные `search_document`/`embedding` с версией текста/модели/выпуска/прав; подготовленные E5-векторы (H16.2 conditional), структурные фильтры и проверка доступа до ранжирования, отказ при недостаточности доказательств; полный пересчёт — эталон; статические узкие таблицы без версии (H17.1) отклонены.
11. **Аналитика и пользовательские данные** — отдельные необязательные/персональные контуры: события/показатели не академические факты; `car.saved_result` — неизменяемый снимок по opaque token hash с server-side digest, release/algorithm/policy refs, revocation/retention/delete событиями.
12. **Расширяемость и совместимость:** 20 строк `compatibility-matrix.csv` для существующих API/UI/CLI/прототипов; P-04/P-21/P-26/P-27/P-32 требуют изменения продукта на Stage 05/06; обратная совместимость не обещается там, где новая семантика исправляет ошибочное поведение.

## 4. Фактические проверки и ограничения

См. `raw-results/`, `acceptance.md`, `GO-NO-GO.md`, `FINAL_REVIEW.md`. Все технические сценарии Stage 04 в `stage04-scenarios.csv` имеют статус `PARTIAL` (аналитическая проверка и/или изолированный smoke), ни один не объявлен PASS полноценного эксперимента. Прототип проверяет composite keys, bitemporal/unknown, конфликт claims, merge/unmerge/цикл, immutable release/manifest + atomic activation + outbox/rollback, seat constraints + Stage 02 reference aggregator (AP-01b/AP-26), typed extension registry, RLS/revocation, saved result digest, CAS 5 editors, projection freshness, idempotency, rollback on failure. Не проверялись production, PG16 parity, нагрузочные окна, пять реальных редакторов, T45, реальное совместное соглашение, полные данные ИТМО/УрФУ, Directus/Playwright, юридические сроки хранения.

## 5. Решение

Предварительно — см. `GO-NO-GO.md`: **CONDITIONAL GO** к Stage 04 (не production). Условия: выполнить программу Stage 04, включая T45, S15–S19/S17, PG16.12 clean deploy, негативные сценарии доступа/отзыва, миграционный dry-run классификаций, реальное совместное соглашение, проверку retention/legal basis и production parity отдельным доступом.
