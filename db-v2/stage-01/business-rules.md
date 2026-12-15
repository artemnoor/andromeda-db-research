# Stage 01 — Действующие бизнес-правила (AS-IS)

> Правило = фактически действующее ограничение/инвариант, подтверждённое кодом, схемой БД, триггером, валидатором или тестом. Формулировки не являются целевыми требованиями БД 2.0; это снимок «как есть».
> Источник по умолчанию — проверенный снимок `1183cfc` (HEAD `1183cfcdee9e6673824720daddf6d68b12d897a8`), если не указано иное.

## A. Выпуски, публикация, неизменяемость (BR-REL)

| ID | Правило | Где обеспечено | Доказательство / ограничение |
|---|---|---|---|
| BR-REL-01 | В БД одновременно не более одного активного выпуска: `active_data_release` имеет слот `slot_key='active'` (PK), ссылается на `data_releases`. | PK/CHECK + `publish_projection`/`rollback_release` | `active_data_release` schema; f4b19/71d8c; health.py |
| BR-REL-02 | Активным может быть только выпуск `status='committed'` и `reconciliation_status IN ('passed','passed_with_gaps')`; view `academic_read.active_release` дополнительно фильтрует по этому условию. | Триггер `trg_active_release_must_be_reconciled`, view `academic_read.active_release` | `a7d2c91e4f60`, `f4b19a7c2d61` |
| BR-REL-03 | Нельзя изменять/удалять активный выпуск и переводить его в невалидный статус (`trg_active_release_cannot_be_invalidated`). | Триггер на `data_releases` | `a7d2c91e4f60`; metadata triggers |
| BR-REL-04 | Перед импортом схема БД должна быть ровно на `REQUIRED_IMPORT_SCHEMA_REVISION` (в коде — `a419d3e81b7c`); иначе публикация отклоняется. | `publish_projection` (`current_schema_revision != REQUIRED_IMPORT_SCHEMA_REVISION`) | `release_publication.py`; `revisions.py:SERVICE_SCHEMA_HEAD="a419d3e81b7c"` |
| BR-REL-05 | Публикация выполняется одной транзакцией под `pg_advisory_xact_lock` + `FOR UPDATE` active-строки; при ошибке откатываются выпуск, архив, proposals/events и активация; диагностика `failed` пишется отдельно после rollback. | `release_publication.py:publish_projection` | docs PROPOSAL_WORKFLOW; тесты `backend/tests/integration/*` (skipped без PG16) |
| BR-REL-06 | Кандидат должен быть основан на текущем активном выпуске: `expected_base_release_id` и `expected_base_source_bundle_sha256` совпадают с active; иначе `StaleReleaseBaseError`, повторный экспорт/ревью обязателен. | `publish_projection`; `proposal_workflow.py` | docs INGESTION_OPERATIONS; code |
| BR-REL-07 | Идемпотентность: повтор с тем же `publication_idempotency_key` и `publication_request_hash` возвращает `idempotent_replay`; тот же ключ с другим хешем — ошибка; с proposals ключ/хеш обязательны. | `import_batches` CHECK + UNIQUE index; `publish_projection` | migration 71d8c; code |
| BR-REL-08 | Повторная загрузка того же `(source_bundle_sha256, mapper_version)`, если выпуск уже активен, даёт `no_op`; если выпуск committed, но не активен — ошибка с требованием явного rollback. | `publish_projection` | code |
| BR-REL-09 | Активный выпуск меняется только операциями `publish` и `rollback`; каждая пишет `release_activation_events` (operation, previous/active/expected id, digest, actor, reason, occurred_at); rollback требует совпадения expected active и verified digest цели. | `release_lifecycle.py:rollback_release`; append-only trigger | `e91532f013ac`; code |
| BR-REL-10 | Archive выпуска (`data_release_bundle_artifacts`) неизменяем после вставки; хранит `archive_format`, `archive_sha256` (regex 64 hex), непустой `archive_bytes`; append-only trigger. | CHECK + `trg_data_release_bundle_artifacts_append_only` | `bb3f647a29c1` |
| BR-REL-11 | В проверенном снимке `a419d3e81b7c` защита committed-фактов установлена не для всех release-scoped таблиц: триггер установлен только на 7 таблицах; остальные таблицы не защищены от UPDATE/DELETE на уровне БД (см. P-01). Действующее правило неполно. | 7 триггеров `*_committed_immutable` в head `a419d3e81b7c` | `a0337fe46f54`; `problem-register.csv` P-01 |
| BR-REL-12 | `release_key` имеет вид `bmstu-2026:<source_bundle_sha256>:<mapper_version>`; генерируется детерминированно; API возвращает его в каждой странице. | `mapping.py`, `queries.py`; тесты | bundle dry-run |

## B. Идентичность и область действия (BR-ID)

| ID | Правило | Где обеспечено | Доказательство / ограничение |
|---|---|---|---|
| BR-ID-01 | Внешний ключ `external_key` — стабильная идентичность строки в пределах выпуска; внутренние UUID (`stable_uuid(uuid5)`) не являются API-контрактом и служат только внутри PostgreSQL. | UNIQUE `(release_id, external_key)`; `mapping.py:stable_uuid`; API docs | schema constraints; docs data-model |
| BR-ID-02 | Код направления/профиля не является глобально уникальным идентификатором: `educational_programs.code` может повторяться у разных профилей (миграция `c81b2907f4a1` сняла `uq_programs_direction_code`); идентичность — `external_key` (+ название/направление). | Схема (нет unique на code); migration c81b | DQ02: 3 кода, 15 программ |
| BR-ID-03 | Строка учебного плана идентифицируется `curriculum_items.external_key`; для новых однозначных строк — `curriculum_item:<plan_key>:identity:<sha256(plan+нормализованное название+кафедра/блок/секция+семестр при повторе)>`; `source_row.identity` хранит подпись. | `docs/data-model/CURRICULUM_IDENTITY.md`; `ingestion/.../curriculum_identity.py` | docs; DQ05 (4 группы дублей) |
| BR-ID-04 | Похожесть названий (similarity/fuzzy) не выбирает канонический ключ и не сливает строки; переименование/неоднозначный повтор остаются `ambiguous`/`manual_review`; удаление из источника не удаляет строку автоматически. | docs CURRICULUM_IDENTITY; parser code | docs; code |
| BR-ID-05 | Все канонические строки привязаны к выпуску `release_id`; составные FK включают `release_id`, запрещая межрелизные ссылки. | 192 FK, из них составные release-scope | metadata; DQ73 = 0 mismatches |
| BR-ID-06 | Неизвестное значение хранится как NULL/отсутствие и не заменяется нулём, городом по умолчанию или «мест нет» (в academic-data). | CHECK допускают NULL; mapper `_as_*` → None; docs | DQ21/DQ22; research T10/T11/T14 |
| BR-ID-07 | Связь «направление ↔ кафедра» и «программа ↔ кафедра» — M:N; у программы допускается несколько кафедр (в снимке 1). Роль кафедры для программы ограничена значениями `owner/coordinator/teaching` или NULL; `verification_status` ∈ {verified, unverified, manual_review}. | CHECK `ck_educational_program_departments_*`; `fk_*_department_release` | metadata; DQ52 (relation_type NULL 152) |
| BR-ID-08 | `direction_departments.source_relation_type` NOT NULL, `relation_type` nullable без CHECK; роль связи не нормализована. | schema | metadata |
| BR-ID-09 | Виды финансирования и квот — справочники в пределах выпуска с UNIQUE `(release_id, code)`. | UNIQUE constraints | metadata |

## C. Ограничения и вычисления приёмной кампании (BR-ADM)

| ID | Правило | Где обеспечено | Доказательство / ограничение |
|---|---|---|---|
| BR-ADM-01 | Год кампании/предложения/пула — `BETWEEN 1900 AND 2200`; количество мест `places >= 0` или NULL; период `valid_from <= valid_to` или NULL; `valid_from/valid_to` не заполняются временем импорта. | CHECK constraints | metadata; docs data-model-and-history |
| BR-ADM-02 | Места хранятся в `competition_pools` с областью (`scope_level`: `offering` / `direction` / `direction_and_target_organization`), видом финансирования и типом квоты; связь с предложениями — M:N `competition_pool_offerings` (UNIQUE `(release_id, pool_id, offering_id)`). | CHECK `ck_competition_pools_scope_level_valid`; UNIQUE | metadata; DQ40/DQ50 |
| BR-ADM-03 | Явные квоты мест (`place_quota_assertions`) — отдельная таблица с `places NOT NULL >= 0`; в текущем bundle/снимке 0 строк, UI использует `competition_pools`. | schema; DQ50 | DQ22 |
| BR-ADM-04 | Предложение приёма может быть не привязано к программе каталога: `catalog_join_status` = `exact_official_codes_and_profile_name` или `unresolved`; `program_id/direction_id/department_id` nullable; неразрешённые коды сохраняются текстом. | schema CHECK? status values; nullable FKs | DQ11: 106 matched / 21 unresolved; docs |
| BR-ADM-05 | Для всех 152 профилей и планов связь `study_plans.program_id` NOT NULL (RESTRICT); статус плана ∈ {parsed, unavailable, unverified}; `profile_link_status` ∈ {verified, unverified, unresolved, manual_review}. | CHECK + FK | metadata; DQ12 (127 parsed, 25 unavailable) |
| BR-ADM-06 | Требования к поступлению хранятся как булево дерево `admission_requirement_sets → nodes` (`AND`/`OR`/`AT_LEAST`/exam): `node_kind ∈ {operator, exam}`; operator требует `operator` и запрещает `exam_id/minimum_score`; exam требует `exam_id`, запрещает `operator/min_count` (CHECK); `minimum_score >= 0` или NULL; `parent_id != id`; `min_count >= 1`; `ordinal >= 0`. | CHECK constraints; self-FK; code | metadata; DQ15: 81 набор, 405 узлов, 0 пустых/сирот |
| BR-ADM-07 | Предложение ↔ набор требований и направление ↔ набор — через `offering_requirement_links`/FK; `relation_type` ограничен CHECK. | schema | metadata |
| BR-ADM-08 | Стоимость — отдельная строка-утверждение `tuition_assertions` (`amount >= 0`, либо NULL; `currency`, `academic_year_label`, `table_category`, `campus_scope`); в текущем снимке 340 записей, 6 учебных лет, `campus_scope` не указан явно. | CHECK; mapper | DQ22/DQ31/DQ32 |
| BR-ADM-09 | Статистика: `admission_year` 1900..2200; `minimum_score`, `maximum_score`, `average_score`, `admitted_count`, `score` — `>= 0` или NULL; `valid_from <= valid_to` или NULL. Соотношение `minimum_score <= maximum_score` ограничением НЕ проверяется (в снимке нарушений нет, DQ31; DQ42 после учёта кафедры — 0 конфликтных групп). | CHECK constraints | metadata; DQ31/DQ42 |
| BR-ADM-10 | Индивидуальные достижения — политики (название, баллы, требуемый документ), не персональные результаты; кампания nullable FK. | schema | `individual_achievement_policies` |
| BR-ADM-11 | Приёмные документы/страницы и result_sources хранят URL/SHA-256/scope/locator; `page_number >= 1`; SHA-256 regex. | CHECK | metadata |
| BR-ADM-12 | В текущем React-приложении при выборе пулов для программы: приоритет exact offering → verified department → direction; пулы `direction_and_target_organization` не атрибутируются программе; BVI-строка внутри квоты не означает общий конкурс; при частично известных местах показывается известная часть/примечание. | `admission-model.ts:selectRelatedPools, quotaMatchesProgram, metricValue, buildAdmissionSummary` | code; tests `admission-bvi`, `admission-model`, `admission-quota-scope` |
| BR-ADM-13 | Проходные баллы в React-приложении берутся исключительно из официальных карточек направлений (коммит `6acc124`); UI различает год, финансирование, квоту; пустые значения не подменяются нулями. | `admission-model.ts`, `admission-results.ts`; commit 6acc124 | docs OFFICIAL_CARD_PASSING_SCORES |

## D. Происхождение, свидетельства и качество (BR-PROV)

| ID | Правило | Где обеспечено | Доказательство / ограничение |
|---|---|---|---|
| BR-PROV-01 | Каждый источник — `source_artifacts` (URL, fetched_at, sha256, byte_size, status_code, storage_status); допустимые `storage_status` перечислены в валидаторе (`saved`, `unavailable`, `failed`, `not_captured`, `omitted_by_user_request`, `omitted_privacy_sensitive_applicant_records`); содержимое может отсутствовать. | validator `bundle.py:ALLOWED_STORAGE_STATUSES`; table CHECK? | DQ60 |
| BR-PROV-02 | Свидетельство `source_evidence` привязано к артефакту и содержит `field_path` (непустой), `locator`, `claim`, `verification_status ∈ {source_backed, unverified, manual_review}`, `observed_at`; `quoted_fragment` допустим, но в снимке NULL у всех 13886. | CHECK + FK | DQ61 |
| BR-PROV-03 | Для 29 типов канонических сущностей evidence-связь хранится в отдельной bridge-таблице с FK `(release_id, target_id)` и `(release_id, evidence_id)` + UNIQUE; связь не обязательна для каждой строки (полнота не гарантируется ограничением). | 29 bridge tables in `accuracy`/моделях | `mapping.py:BRIDGE_TARGETS`; DQ13 |
| BR-PROV-04 | Сырые наблюдения `source_observations` хранят `dataset_name` + `payload JSONB`; payload не отдаётся публичным API. | mapper; queries/docs API_READINESS | code |
| BR-PROV-05 | Явные связи между записями — `source_relationships` (relation_type, source_key, target_key, evidence_kind, source_artifact_id, source_url, source_locator); целостность ключей проверяется валидатором/приложением, не FK. | schema; DQ10 | DQ10: 7 типов, 0 unresolved; DQ62: 2912 без artifact |
| BR-PROV-06 | Неразрешённые/конфликтные случаи попадают в `manual_review_items` (`status ∈ open/resolved/dismissed`, `issue_code`, `subject_type/key`, `source_key`, `target_key`, `candidate_keys`, `summary`); `/api/v1/data-gaps` отдаёт только `open`. | CHECK; queries.manual_reviews | DQ14: 560 open |
| BR-PROV-07 | Валидатор bundle не пропускает персональные поля абитуриентов (`PERSONAL_FIELD_NAMES`, кроме `SAFE_APPLICANT_FIELDS`) и запрещает вложенные/абсолютные пути; нормализованный пакет проверяется по закрытому списку требуемых файлов и полей. | `backend/packages/release-bundles/src/.../bundle.py` | code; bundle validate |
| BR-PROV-08 | Предупреждения/неразрешённые точные ссылки не блокируют выпуск, а переводят `reconciliation_status='passed_with_gaps'`; строгие ошибки валидации — блокируют. | `publish_projection`; validator | code; bundle validate (0 errors, 1 warning, 167 nested unresolved) |

## E. Модерация и предложения (BR-MOD)

| ID | Правило | Где обеспечено | Доказательство |
|---|---|---|---|
| BR-MOD-01 | Статусы предложения: `DRAFT → VALIDATED → NEEDS_REVIEW → APPROVED → PUBLISHED` / `REJECTED` / `CONFLICTING → DRAFT`; недопустимые переходы отклоняются; `REJECTED`/`PUBLISHED` терминальны. | domain `andromeda_ontology.proposals` + CHECK `proposals.status`; `ProposalApplicationService` | docs PROPOSAL_WORKFLOW; `proposals.py` |
| BR-MOD-02 | Каждое изменение предложения увеличивает `version`/`current_revision` (CAS); ожидаемая версия обязательна; устаревшая версия → конфликт; идентичная команда реплеится по `idempotency_key`/`request_hash`, другая с тем же ключом отклоняется. | CHECK version>0, UNIQUE events; `SQLAlchemyProposalRepository` | migration 71d8c; tests |
| BR-MOD-03 | `APPROVED`/`PUBLISHED` требуют непустой `review_event_id` (SHA-256), `PUBLISHED` требует `published_release_id`; `DRAFT/VALIDATED/NEEDS_REVIEW/CONFLICTING` — без них. Evidence-ссылка обязательна для validation/approval; rejection требует непустую причину. | CHECK constraints; `ProposalApplicationService._require_evidence` | migration 71d8c; code |
| BR-MOD-04 | `proposal_revisions`, `proposal_evidence_refs`, `proposal_events` — append-only (UPDATE/DELETE запрещены триггером); события содержат actor, reason, previous/next status, aggregate_version, resulting_release_id. | 3 append-only triggers | migration 71d8c |
| BR-MOD-05 | Rebase конфликтного предложения создаёт новую ревизию против нового активного выпуска; публикация проверяет точное соответствие proposal-команды materialized строке bundle и review event ID (пересчёт SHA-256). | `proposal_workflow.py`, `publication.py:_validate_proposal_bundle_binding` | code; docs |
| BR-MOD-06 | Авторизация: внутренние use cases по умолчанию запрещают (`DenyProposalAuthorization`); CLI использует `TrustedInternalCLIProposalAuthorization` с actor = OS-пользователь; `--actor`/CSV `reviewed_by` не повышают права. | `application/proposals.py`; `proposal_workflow.py` | code; docs |
| BR-MOD-07 | HTTP-запись предложений/публикаций отсутствует (только GET); CLI — доверенный локальный оператор. | `routers/v1.py`; OpenAPI | schema-openapi; tests |

## F. Классификация предметов (BR-CLS)

| ID | Правило | Где обеспечено | Доказательство |
|---|---|---|---|
| BR-CLS-01 | Таксономия версионируется (`taxonomy_key`, `taxonomy_version`), категории имеют код/название/определение/порядок; в снимке `bmstu-subject-domain-16:v1`, 16 категорий. | PK/FK; `subject_taxonomies/categories` | schema; DQ74 |
| BR-CLS-02 | Каждый факт классификации ссылается ровно на один объект — `catalog_course_id` XOR `curriculum_item_id`; категория существует в таксономии; confidence ∈ [0,1]; входной SHA-256 валиден; `review_status ∈ {classified, needs_review}`. | CHECK `num_nonnulls(...)=1`, FK на категорию, CHECK | metadata; DQ65 |
| BR-CLS-03 | Классификация и таксономия append-only (`academic_data_reject_subject_classification_mutation`); новая версия — новая запись/запуск. | 4 append-only triggers | `de41afbb52c8` |
| BR-CLS-04 | Импорт классификации принимает только завершённый запуск с совпадающим digest выпуска, полным покрытием всех входных ключей, валидными вероятностями/ответом; частичный checkpoint не публикуется. | `classification/importer.py`, `jev.py` | docs SUBJECT_CLASSIFICATION; code |
| BR-CLS-05 | Порог `needs_review`: confidence < 0.70, разница топ-2 < 0.10, выбранный код ниже другого по вероятности, одинаковое название в одном типе источника получило разные ответы (документировано; в снимке 4240 needs_review). | `classification/importer.py`/docs | docs; DQ65 |
| BR-CLS-06 | Публично/в профтесте отображается категория; confidence и review_status в UI не показываются (исторические данные v3); классификация не переписывает исходные записи. В текущем публичном bundle классификация отсутствует (0 строк после импорта); public snapshot v1.0.1 содержит 3750 review_rows. | docs; React model | docs SUBJECT_CLASSIFICATION; DQ65 historical; P-08 |

## G. API и чтение (BR-API)

| ID | Правило | Где обеспечено | Доказательство |
|---|---|---|---|
| BR-API-01 | Академические маршруты `/api/v1` — GET; запрос выполняется в одной `REPEATABLE READ`, `SET TRANSACTION READ ONLY` транзакции; все чтения привязаны к одному `active_data_release` на время запроса. Проф-test POST `/api/v1/prof-test/results` и `/resolve` вынесены из read-only академического пути и работают через SECURITY DEFINER функции. | `dependencies/queries.py:get_queries`; `routers/prof_test_results.py` | code; OpenAPI 29 paths (27 GET + 2 POST); PG16 tests |
| BR-API-02 | Если активного валидного выпуска нет — 503 `active_release_unavailable`; проверка версии PostgreSQL/identity при подключении; statement_timeout. | `queries.py`/`main.py`; `verify_server_identity` | code |
| BR-API-03 | Пагинация по `external_key` с курсором; `limit` 1..100; `next_cursor`; каждая страница содержит `release_key`; невалидный курсор → 422 `invalid_cursor`. | `read_repository.page`; main.py | code; tests |
| BR-API-04 | Публично не отдаются raw `source_observations.payload`, кандидаты/предложения, rule packs; `/data-gaps` отдаёт только открытые manual review. | queries/docs API_READINESS | code; v1.py |
| BR-API-05 | Ответы содержат source references/evidence (где есть bridge) и `data_gaps`; неизвестные поля остаются NULL, не подменяются. | queries.py `_sourced`/`_source_references` | code; tests |
| BR-API-06 | Совместные предложения (shared offering programs) проверяются по `source_relationships` типа явной связи, evidence, release, program identity, campus, direction. | `queries.py:_prefetch_shared_offering_programs`; migration c7e2b | docs ARCHITECTURE; code |
| BR-API-07 | Ошибки API — единый конверт `{error:{code,message,request_id,field_issues}}`; коды 404/422/503. | `main.py`; `ApiErrorEnvelope` | code; tests contracts |
| BR-API-08 | `POST /api/v1/prof-test/results`: тело JSON ≤64 КБ, snapshot ≤48 КБ, token ровно 43 символа base64url (32 случайных байта); только `application/json`; ответ `created|existing`; конфликт токена с другим payload → 409; ошибки 400/413/415/422; заголовки `Cache-Control: no-store`, `X-Robots-Tag: noindex, nofollow, noarchive`, `Referrer-Policy: no-referrer`. | `routers/prof_test_results.py`, `application/prof_test_results.py` | code; contract tests; PG16 migration |
| BR-API-09 | Сервер хранит только SHA-256 токена (`token_sha256`), `payload` JSONB, `payload_sha256`, `release_key` (текст 1..512), `schema_version` (≥1), `created_at`; `prof_test_saved_results` недоступна PUBLIC/API/Directus ролям; `EXECUTE` create/resolve выдан только `andromeda_api_runtime`; функция не пересчитывает `payload_sha256` (P-32). | migration d1f4c7a92b60; `repositories/prof_test_results.py` | PG16 privileges; reproductions |
| BR-API-10 | Сохранённый результат неизменяем; нет endpoint удаления/отзыва/expiry, нет rate limiting/квоты в публичном приложении; `release_key` и `programKey` в payload не проверяются FK/каталогом (P-26..P-28). | code/schema; отсутствие механизмов | reproductions; prof-test postgres tests |
| BR-API-11 | Внешний сборщик аналитики получает события только при `VITE_ANALYTICS_SITE_ID`; opt-out в localStorage; поисковые запросы и ответы профтеста не отправляются. | `frontend/src/shared/analytics` | code |

## H. Frontend (BR-UI)

| ID | Правило | Где обеспечено | Доказательство |
|---|---|---|---|
| BR-UI-01 | Все академические чтения закреплены за одним `release_key`; при смешении выпусков между запросами/страницами — `AcademicReleaseMismatchError`, без показа смешанных данных. | `shared/api/client.ts` (`collectPages`, `assertSingleRelease`); `admission-api.ts`; `comparison/api.ts` | code; tests |
| BR-UI-02 | Сравнение ограничено 3 программами; избранное/сравнение/оценки абитуриента хранятся в localStorage с каноническими и прежними ключами (`andromeda.favorites.v1`, `andromeda.compare.v1`, `andromeda.applicant.v1`, overflow key); миграция прежних ключей без удаления при ошибке записи. | `shared/browser-state/storage.ts` | code; tests `browser-state` |
| BR-UI-03 | Профтест: ответы в `sessionStorage["andromeda.prof-test.session.v1"]` привязаны к `release_key`, лимит 32 КБ; snapshot JSON должен совпадать по `release_key`, taxonomy и counts с API/планами; иначе ошибка, без смешивания версий. | `prof-test/session.ts`, `api.ts` | code; tests |
| BR-UI-04 | `?data=demo` в старом vanilla-приложении — явный демо-режим с баннером; live API ошибки не переключают в demo. | docs README/QA; `frontend/legacy` | docs; tests |
| BR-UI-05 | Профтест: интересы/avoid имеют ограничения (`MAX_INTERESTS`, `MAX_AVOID`, `MAX_COMPARISONS`), пары сравнения уникальны, нельзя выбирать оба sentinel-значения; ranking детерминирован. | `prof-test/session.ts`, `model.ts` | code |
| BR-UI-06 | Аналитика отправляется только при `VITE_ANALYTICS_SITE_ID`; уважает opt-out; не отправляет поисковые запросы и ответы профтеста; `anonymous_id` — локальный UUID. | `frontend/src/shared/analytics/analytics.ts` | code |
| BR-UI-07 | Страница `/feedback` только внешние ссылки Telegram/VK; форма обратной связи в БД не сохраняется. | `app/routes/feedback.tsx` | code |

## I. Сохранённые результаты профтеста и служебные сервисы (BR-PROF / BR-ADM)

| ID | Правило | Где обеспечено | Доказательство |
|---|---|---|---|
| BR-PROF-01 | Результат профтеста сохраняется только как immutable-снимок по opaque-токену: клиент хранит plaintext token в sessionStorage/URL fragment, сервер — только SHA-256; восстановление возможно только при знании токена; список/перечисление результатов невозможно. | `prof_test_saved_results`; SECURITY DEFINER resolve; `frontend/src/features/prof-test/result-share.ts` | migration d1f4c7a92b60; PG16 tests; reproductions |
| BR-PROF-02 | Идемпотентность: повтор того же токена и того же canonical payload возвращает `existing`; тот же токен с другим `payload_sha256` возвращает `conflict` (409); `schema_version` берётся из payload и должен быть ≥1; payload — JSON object ≤65 536 байт (pg_column_size); API ограничивает snapshot 48 КБ. | `prof_test_saved_result_create`; `application/prof_test_results.py` | migration; tests; reproductions |
| BR-PROF-03 | Снимок не участвует в release projection и не обновляется триггером `refresh_directus_read_model`; `release_key` — свободный текст без FK, ссылки payload (programKey/code/reasons) не проверяются БД; снимок отображается как исторический без пересчёта по текущему выпуску. | schema; `frontend/src/features/prof-test/saved-result-view.tsx` | schema; P-27; reproduction |
| BR-ADM-01 | `site-editor` — отдельный single-admin сервис: вход по scrypt-verifier, сессионная cookie `__Host-…` (https_only, same_site strict, max_age 3600), host/HTTPS boundary; редактирует только контент сайта в SQLite `state` (`draft`/`published`/`previous`, optimistic lock по revision), не академические таблицы. | `backend/services/site-editor/editor.py`, `academic.py` | static review; README; defaults.json отсутствует (P-31) |
| BR-ADM-02 | `sqladmin` — отдельный single-admin read-only просмотр: `TrustedHost` только localhost/127.0.0.1, `default_transaction_read_only=on`, роль `andromeda_sqladmin` с SELECT на 10 views `academic_read`; в публичный API/сайт не входит; credentials вне repo. | `backend/services/sqladmin/app.py`, `read_access.sql` | static review; no tests; P-14/P-19 |
| BR-ADM-03 | Доступ к академическим данным остаётся разграниченным: `andromeda_api_runtime` — SELECT 65 public tables + DML только 4 proposal-таблиц + EXECUTE 2 prof-test функций; `andromeda_api_readonly`/`andromeda_directus_readonly`/`directus_runtime` не имеют DML канонических таблиц; владелец/миграционная роль имеет полные права (риск P-01). | migrations; PG16 privilege checks | current-test-results/pg16-privileges.json; P-01/P-14 |
