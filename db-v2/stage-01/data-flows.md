> Основной объект: публичная Андромеда `70d780f` / `v1.0.1` (head `d1f4c7a92b60`, 17 миграций); исторический проверенный снимок `1183cfc` / `a419d3e81b7c` сохранён в `historical/` и `current-version-delta.md`.
> Источники истины — публичный код `v1.0.1`, проверки на PostgreSQL 16.12 и локальные read-only диагностики; production не опрашивался.
> Ссылки на файлы даны относительно корня публичного продукта `70d780f`. Секреты и `.env` не цитируются.

## 0. Общая схема потоков

```mermaid
flowchart LR
  SRC["Внешние источники МГТУ: каталог, приказы, PDF планов, стоимость"] --> CAP["backend/services/ingestion: capture / parse (BMSTU adapter)"]
  CAP --> BUNDLE["Review-only bundle: data/*.jsonl + source_artifacts + provider events"]
  BUNDLE --> PROPOSAL["Proposal workflow: andromeda-bmstu ingest stage/diff/review-template/review"]
  PROPOSAL --> PROPOSALS_DB[("proposals / revision / evidence / events")]
  PROPOSAL --> REVIEWED["Reviewed bundle: review_decisions.jsonl + manifest"]
  REVIEWED --> PUB["PublicationApplicationService.publish_bundle -> publish_projection"]
  PROPOSALS_DB --> PUB
  PUB --> DB[("PostgreSQL public: data_releases, active_data_release, canonical rows, source_evidence, bridges")]
  PUB --> ARCH[("data_release_bundle_artifacts")]
  PUB --> ACT[("release_activation_events")]
  DB --> TRG["trigger refresh_directus_read_model()"]
  TRG --> DR[("directus_read.* 57 таблиц")]
  DB --> API["FastAPI /api/v1 (академические GET + prof-test POST save/resolve; repeatable read; pinned active release)"]
  DB --> DIR["Directus (read-only viewer)"]
  API --> WEB["frontend: /, /discover, /programs, /programs/:slug, /compare"]
  API --> VANILLA_WEB["frontend/legacy: 9 vanilla страниц"]
  API --> SNAP["scripts/generate-prof-test-profile-snapshot.mjs -> public/data/prof-test-profile-snapshot.json"]
  API --> RESULT_DB[("prof_test_saved_results + SECURITY DEFINER функции")]
  WEB --> BROWSER[("localStorage / sessionStorage")]
  WEB --> AN["POST внешний сборщик аналитики (внешний сборщик, не в БД)"]
```

---

## 1. Первичный импорт проверенного пакета (`academic-data bundle import --commit`)

**Путь:** `backend/services/api/src/andromeda_api/cli.py:run_database_upgrade / add_bundle_commands`
→ `backend/services/api/src/andromeda_api/application/importer/cli.py:execute_bundle_import`
→ `backend/services/api/src/andromeda_api/application/importer/persistence.py:run_bundle_import`
→ `backend/services/api/src/andromeda_api/application/publication.py:publish_reviewed_bundle` / `PublicationApplicationService.publish_bundle`
→ `backend/packages/release-bundles` (валидация ZIP/каталога, защита от path traversal)
→ `backend/services/api/src/andromeda_api/application/importer/mapping.py:project_bundle` (`DATASET_MAPPING_REGISTRY`, 29 наборов `data/*.jsonl`; закрытый реестр: неизвестный файл = fail closed)
→ `backend/packages/db/src/andromeda_db/repositories/release_publication.py:publish_projection`.

**Условия и шаги `publish_projection`:**
1. Проверка `verify_server_identity` (PostgreSQL 16, имя БД, окружение; development — `*_dev`, test — `academic_data_test`).
2. Проверка `current_schema_revision(engine) == REQUIRED_IMPORT_SCHEMA_REVISION` (в текущем коде `d1f4c7a92b60`; иначе отказ до записи).
3. `pg_advisory_xact_lock(RELEASE_PUBLICATION_LOCK_KEY)` и `SELECT ... FROM active_data_release WHERE slot_key='active' FOR UPDATE`.
4. Если передан `idempotency_key` — поиск в `import_batches`; точный повтор с тем же `request_hash` возвращает `outcome=idempotent_replay`; тот же ключ с другим телом — ошибка. Без прогона proposal порядок ключа/хеша опционален, с proposals обязателен.
5. Если уже есть committed-выпуск с тем же `(source_bundle_sha256, mapper_version)`: если он активен → `outcome=no_op`; если не активен → ошибка «use explicit rollback».
6. Проверка базового выпуска: `expected_base_release_id` и `expected_base_source_bundle_sha256` должны совпасть с заблокированным активным выпуском; иначе `StaleReleaseBaseError`.
7. В одной транзакции: `INSERT import_batches(status=staging)`; `INSERT data_releases(status=staging, schema_revision=...)`; `INSERT data_release_bundle_artifacts` (сжатый архив + SHA-256); `_insert_projection_rows` (вставка строк во все канонические таблицы и evidence bridges с `release_id`); `_reconcile_database` (сверка ожидаемых и вставленных counts); при proposals — `publish_proposals_in_transaction`.
8. Обновление `data_releases.status='committed'`, `reconciliation_status='passed'|'passed_with_gaps'`, `reconciliation_summary`; `import_batches.status='committed'`.
9. `INSERT ... ON CONFLICT UPDATE active_data_release` (`slot_key='active'`) — триггер `refresh_directus_read_model_after_active_release_change` синхронно перестраивает 57 таблиц `directus_read.*`.
10. `INSERT release_activation_events(operation='publish', previous_release_id, active_release_id, expected_active_release_id, source_bundle_sha256, actor)`; COMMIT. При ошибке транзакция откатывается; после отката отдельно пишется `import_batches(status='failed')` (`_record_failed_batch`).

**Задействованные таблицы (основные):** `import_batches`, `data_releases`, `data_release_bundle_artifacts`, `active_data_release`, `release_activation_events`, все канонические (`universities`, `directions`, `departments`, `direction_departments`, `educational_programs`, `educational_program_departments`, `catalog_courses`, `study_plans`, `curriculum_items`, `admission_campaigns`, `campaign_calendar_events`, `funding_types`, `quota_types`, `program_offerings`, `competition_pools`, `competition_pool_offerings`, `place_quota_assertions`, `admission_exams`, `admission_requirement_sets`, `admission_requirement_nodes`, `offering_requirement_links`, `tuition_assertions`, `historical_admission_statistics`, `admission_statistics`, `individual_achievement_policies`, `admission_documents`, `admission_document_pages`, `admission_result_sources`), provenance (`source_artifacts`, `source_observations`, `source_evidence`, `source_relationships`, `manual_review_items`) и 29 evidence-bridge таблиц.

**Проверенный факт (PG16.12, `70d780f`):** `academic-data bundle validate --input backend/data/bmstu-2026` — `valid=true`, 0 ошибок, 1 предупреждение, 22 024 записи, 551 source artifact, 560 manual_review, digest `296d966d921e8640f149b21a317000997084e3858e1704c48bd21cfcd0404f2c`; `bundle import --dry-run` — `database_connection_opened=false`, release key `bmstu-2026:296d966d...:bmstu-2026-bundle-v5`; `--commit` на PG16 — committed, `reconciled=true`. Исторический `1183cfc` bundle имел digest `1b44c9ec...` из-за CRLF при идентичном содержании данных. См. `current-test-results/` и `current-version-delta.md`.

---

## 2. Поток сбора и разбора BMSTU (capture → … → commit)

**CLI:** `backend/services/ingestion/src/andromeda_parser/cli.py` (`andromeda-bmstu ingest capture|parse|parse-admission-plan|stage|diff|probe|review-template|remoderate|review|validate|dry-run|commit`); обёртка-композиция — `backend/services/ingestion-cli/src/andromeda_ingestion_cli/cli.py` + `proposal_workflow.py`.

1. **Capture** — `backend/services/ingestion/src/andromeda/ingestion/universities/bmstu/capture.py:BmstuSource.capture(mode="fixture"|...)`, `_capture_live`, `parse_orders_manifest`; фикстуры читаются из `backend/tests/fixtures/bmstu/ingestion`; живой режим ограничен `fetch_policy.py`/`probe.py`. Сохраняются сырые снимки и манифест источников.
2. **Parse** — `backend/services/ingestion/src/andromeda/ingestion/universities/bmstu/adapter.py:BmstuUniversityAdapter.parse` и парсеры `.../parser/campaign_2026/{admissions,program_cards,catalog,curricula,tuition,competition_lists,admission_information,olympiads}` + `parser/curriculum.py`, `parser/admission_orders.py`, `normalizers/*`; `andromeda_parser/ingest.py:parse_capture` формирует `ParseReport`.
3. **Stage** — `ingest stage --parse-report ... --output ... [--bootstrap --base ...]`; в обычном режиме `export_active_release_bundle` экспортирует архив активного выпуска (из `data_release_bundle_artifacts`) и строит кандидаты с `expected_base_release_id` и digest; bootstrap разрешён только при пустом active-слоте (`assert_empty_active_slot`). Для первичного импорта также используется `academic-data bundle import --commit --input backend/data/bmstu-2026`.
4. **Diff / review** — `ingest diff` (классы `new`, `changed`, `unchanged`, `conflicting`, `unreviewed`, `potentially_removed`; сравнение только по точному `external_key`), `review-template` (предзаполнение только allowlist безопасных полей), `review` (материализация `review_decisions.jsonl` с `event_id = sha256(canonical event core)`), `remoderate` (возврат отклонённых кандидатов).
5. **Proposal-слой** — `proposal_workflow.register_candidate_bundle` создаёт/валидирует `proposals` (UUID5 от стабильного ключа, `DRAFT→VALIDATED`), `review_candidate_bundle` создаёт решения/переходы (`APPROVED` требует `review_event_id` и evidence; `REJECTED` требует причину), `apply_candidate_diff` связывает diff; `publication_commands` собирает `ProposalPublicationCommand` с ожидаемыми версиями/хешами.
6. **Validate / dry-run / commit** — `validate` проверяет bundle (`backend/packages/release-bundles`), `dry-run` строит проекцию без открытия БД (историческая реализация в `importer/persistence.py` → `publication.dry_run_bundle`), `commit` → `publish_reviewed_bundle` → тот же `publish_projection` (единственный канонический публикатор).

**Правила безопасности из кода и docs:** спарсенные частичные источники не удаляют записи; `potentially_removed` — только отчёт; retirement-предложение требует отсутствия цели в материализованном датасете; exact-key идентичность; отсутствующие/неизвестные поля не затирают известные; `reviewed_by` не может подменить OS-пользователя (`TrustedInternalCLIProposalAuthorization`); `--actor` не даёт прав.

---

## 3. Повторный импорт, идемпотентность, конкуренция

- **Тот же активный bundle** (`source_bundle_sha256` + `mapper_version`): `publish_projection` возвращает `no_op` без создания нового выпуска. Это проверено тестами (`backend/tests/integration/test_postgres_import.py`, `backend/tests/integration/test_proposals_postgres.py` — 29 skipped в локальном baseline без PG16).
- **Повтор команды с publication idempotency key** (`ingestion-commit:<digest>`): `import_batches.publication_idempotency_key` UNIQUE + `publication_request_hash`; точный повтор → `idempotent_replay`, несовпадение хеша → `BundleImportError`.
- **Конкурирующие публикаторы**: advisory lock + `FOR UPDATE` на active; второй со устаревшим base получает `StaleReleaseBaseError`; предложения переводятся в `CONFLICTING` после rollback отдельной аудит-транзакцией (`mark_proposals_conflicting`).
- **Конкурирующие правки предложений**: `proposals.version` CAS + `proposal_events` c UNIQUE `(proposal_id, idempotency_key)` и `(proposal_id, aggregate_version)`; повтор идентичной команды возвращает запись, другая команда с той же версией — конфликт.
- **Фактическое покрытие:** текущий public `v1.0.1` на PG16.12: полный прогон 299 тестов — 279 passed/18 skipped/2 failed; один FAIL — P-33 (устаревшие ожидания 311/783/498), второй — OSError No space left on device (повтор PASS); 9 skipped выполнены отдельно (6 classification repair postgres, 3 prof-test postgres) => 289 passed; 9 skipped remain BLOCKED (Directus/live PDF/snapshot/profile job). Исторический baseline `1183cfc`: 181 passed/29 skipped/1 warning (`evidence/pytest-baseline.log`).

---

## 4. Ручное редактирование и модерация

- В текущем academic-сервисе **нет HTTP-маршрутов записи академических данных** (`backend/services/api/src/andromeda_api/routers/v1.py` — только GET); при этом в `main.py` добавлен `prof_test_results_router` с двумя POST (`/api/v1/prof-test/results`, `/resolve`), OpenAPI содержит 29 путей (27 GET + 2 POST). Новые сервисы `site-editor` (SQLite-контент сайта) и `sqladmin` (read-only просмотр) не пишут академические таблицы. Редактирование академических данных идёт через:
  1) доверенный локальный CLI (`andromeda-bmstu ingest ...`, `academic-data release ...`), политика `TrustedInternalCLIProposalAuthorization` (actor = `getpass.getuser()` из `proposal_workflow`/`publication`, `cli.py`);
  2) application services `ProposalApplicationService` (и `ProfTestResultService` для сохранения снимка результата профтеста)
   (`backend/services/api/src/andromeda_api/application/proposals.py`): `create_proposal`, `validate_proposal`, `mark_needs_review`, `mark_conflicting`, `approve_proposal`, `reject_proposal`, `rebase_conflicting_proposal`, `publication_command`, `publish_proposal`;
  3) `SQLAlchemyProposalRepository` (`backend/packages/db/src/andromeda_db/repositories/proposals.py`): `create`, `transition`, `rebase`, `events_for/revisions_for/evidence_for`; таблицы `proposals`, `proposal_revisions`, `proposal_evidence_refs`, `proposal_events`.
- **Directus** — только просмотрщик: `andromeda_directus_runtime` читает `directus_read.*` и может писать только `directus_meta`; metadata applier (`backend/platform/directus/metadata/apply_metadata.py`) не меняет канонические таблицы. В локальном снимке Directus-схем нет (появились в `f4b19a7c2d61`).

---

## 5. Обновление стоимости и приёмных кампаний

- **Источник:** `backend/data/bmstu-2026/data/tuition.jsonl` (340 записей, 2021/22–2026/27), `admission_campaigns.jsonl` (1 кампания 2026), `campaign_dates.jsonl`, `competition_pools.jsonl`, `admission_statistics.jsonl`, `historical_admission_statistics.jsonl`, `admission_plan_source_rows.jsonl`, `tuition_source_tables.jsonl`.
- **Маппинг:** `DATASET_MAPPING_REGISTRY` в `mapping.py` → `tuition_assertions`, `admission_campaigns`, `campaign_calendar_events`, `competition_pools`/`competition_pool_offerings`, `admission_statistics`, `historical_admission_statistics`, `source_observations` (сырые таблицы сохраняются verbatim).
- **Изменение:** только через новый выпуск (immutable release); in-place UPDATE не предусмотрен приложением. В текущем head `academic_data_guard_committed_fact` защищает от изменения только 7 таблиц, включая `competition_pools`, `tuition_assertions`, `admission_statistics`, `historical_admission_statistics`, `admission_requirement_sets`, `individual_achievement_policies`, `place_quota_assertions`; из 67 таблиц с `release_id` 10 покрыты trigger неизменяемости/append-only, 57 не покрыты (включая 22 канонические таблицы каталога; см. problem-register P-01).
- **Временные поля:** `valid_from/valid_to` NULL у всех 340 записей стоимости, 940 пулов, 318 текущих и 889 исторических статистик (DQ32 current); `admission_campaigns.year` — годовой контекст; учебный год стоимости — строка `academic_year_label`.
- **Проверка:** после публикации `_reconcile_database` сверяет counts; `publish_projection` выставляет `reconciliation_status=passed_with_gaps`, если есть warnings или unresolved exact references.
- **Целевые организации/квоты (head):** миграция `b62d4e91a8c3` добавила `target_organization`, `_inn`, `_kpp`, `_ogrn`, `target_region`, `campus_label_in_document` в `competition_pools`; в локальном снимке v3 этих колонок нет, поэтому 104 target-пула выглядят как повторяющиеся группы.

---

## 6. Конфликтующие источники

- Конфликты **не перезаписываются автоматически**: строки-наблюдения и разные утверждения сохраняются; в `manual_review_items` открыто 560 записей (локальный снимок v3, DQ14): `record_reference_unresolved` 167, `tuition_direction_unresolved` 100, `authoritative_direction_quota_conflict` 80, `catalog_page_link_not_found_in_catalog_html` 53, `historical_statistic_direction_unresolved` 37, `historical_statistic_department_unresolved` 24, `profile_plan_has_no_downloadable_file` 22, `offering_to_catalog_profile_unresolved` 21, `official_source_fetch_failed` 18 и др.
- Валидатор bundle сообщает `unresolved_nested_references=167` и 1 warning `MANUAL_REVIEW_KEYS_NOT_CANONICAL_RECORDS` (22 строки) — `evidence/bundle-validate-current.json`.
- Правила приоритета источников (research H06.2) в текущем коде как отдельный механизм не реализованы; спорные значения либо остаются отдельными строками, либо попадают в ручную проверку.
- Для `competition_pools` без нормализованной организации конфликтующие по ключу строки сохраняются раздельно; UI-логика (React) исключает `direction_and_target_organization` из атрибуции программе (`admission-model.ts:quotaMatchesProgram`, `selectRelatedPools`) и группирует места с приоритетом exact-offering → department → direction.

---

## 7. Удаление, снятие с публикации, восстановление

- **Удаление фактов:** приложением не выполняется. `ingest` diff: `potentially_removed` не удаляет; proposal `RETIRE` требует отсутствия строки в целевом материализованном датасете (проверка `_validate_proposal_bundle_binding`: `is_retirement`). FK по `release_id` имеют `ON DELETE CASCADE` (141 FK в снимке) — при удалении строки `data_releases` каскадно удаляются все её данные; триггер `trg_active_release_cannot_be_invalidated` запрещает менять/удалять активный выпуск.
- **Откат/переключение:** `backend/packages/db/src/andromeda_db/repositories/release_lifecycle.py:rollback_release` (меняет `active_data_release.release_id` на проверенный предыдущий выпуск, пишет `release_activation_events operation='rollback'`, обновляет Directus-проекцию триггером); `adopt_legacy_archive` привязывает архив с точным digest к существующему выпуску; `require_empty_active_slot` — для bootstrap.
- **Восстановление:** в исследовании (H11.1/H11.2) подтверждено на стенде; в production-репозитории backup/restore не верифицирован (docs KNOWN_ISSUES, MIGRATION_REPORT). Архив bundle (`data_release_bundle_artifacts.archive_bytes`) хранится в PostgreSQL без квоты/retention/pruning.

---

## 8. Сравнение программ и учебных планов

**Маршрут:** `frontend/app/routes/compare.tsx` → `src/features/comparison/api.ts:loadProgramComparison`.
1. `loadCatalog` → `/api/v1/release`, `/api/v1/programs`, `/api/v1/directions`, `/api/v1/departments` (собирает страницы по курсору, до 500 страниц).
2. `getProgramAdmission(program, {expectedReleaseKey})` (`src/features/catalog/admission-api.ts`) → `/api/v1/campaigns`; `/campaigns/{key}/offerings`, `/calendar`, `/place-quotas`; `/api/v1/requirements?campaign_key=...&direction_key=...`; `/api/v1/competition-pools?campaign_key=...&direction_code=...`; `/api/v1/statistics?kind=historical|admission&...`; `/api/v1/tuition?direction_code=...`. Все ответы проверяются `assertSingleRelease` на единый `release_key`.
3. `getStudyPlans(program.external_key)` → `/api/v1/study-plans?program_key=...`; `getStudyPlanItems(plan.external_key)` → `/api/v1/study-plans/{key}/items?limit=...`; `getTaxonomy(...)` → `/api/v1/subject-taxonomies/bmstu-subject-domain-16/v1`.
4. В браузере `loadProgramComparison` повторно запрашивает `/api/v1/release` после загрузки и сверяет, что выпуск не сменился (`activeAfterRead`); иначе `AcademicReleaseMismatchError`.
5. Расчёт: `comparison/model.ts` (выбор последнего verified-плана `selectLatestVerifiedPlans`, матрица дисциплин, часы/ЗТ, категории), `admission-model.ts` (`buildAdmissionSummary`, места по funding/quota, проходные баллы, стоимость). Сравнение ограничено 3 программами; выбор хранится в localStorage (`shared/browser-state`).
6. **Серверная логика** отдаёт сырые строки и факты; агрегация/расчёты выполняются на клиенте. Для программ без однозначного плана (`missing/ambiguous/needs-review/unavailable`) UI показывает причину и не подставляет старую версию (`compare.tsx:planStatusMessage`).

---

## 9. Поиск

- Текущий React-каталог: `frontend/src/features/catalog/catalog-search.tsx` — фильтр на клиенте по подстроке (`toLocaleLowerCase("ru").includes(query)`) по названию, коду, кафедре/направлению; подсказки — по тем же строкам. Серверного поискового endpoint, индекса `tsvector`/trigram или векторного поиска в academic-сервисе **нет** (в схеме `head` нет FTS-колонок/индексов; проверено metadata).
- Полный каталог загружается постранично `loadCatalog` (limit=100; MAX_PAGES=500; каждая страница содержит release_key; при смешении выпусков — ошибка).
- Старый vanilla frontend `frontend/legacy/app.js` также использует `/api/v1/...` и локальные данные демо-режима (`?data=demo`).
- Исследование этапов 4–7 показывает слабость подстрокового поиска на перефразировках (S14; T-сценарии К16; H16.1/H16.2); этап 11 подтвердил выигрыш E5 с готовыми векторами, но в текущем production-монолите он не внедрён.

---

## 10. Аналитика

- **Текущий React:** `frontend/src/shared/analytics/analytics.ts` (`analyticsEnabled`, `trackEvent`, `trackOutbound`, `trackClientError`, `trackPerformance`) + `client-observers.ts` + `route-analytics.tsx`. Включена только при `VITE_ANALYTICS_SITE_ID`; в DEV требует `VITE_ANALYTICS_DEBUG=true`; уважает `localStorage["andromeda.analytics.disabled"]="true"`. Отправляет `fetch("внешний сборщик аналитики", {method:"POST", credentials:"omit", keepalive:true})`; `anonymous_id` — случайный UUID в `localStorage["andromeda.analytics.visitor.v1"]`; передаются pathname, UTM-параметры, referrer origin+path, screen, language, page_title, type (pageview/custom/outbound/error/performance), properties; исключены поисковые запросы и ответы профтеста. Сборщик `внешний сборщик аналитики` **не входит** в репозиторий и academic-БД; таблиц аналитики в academic-схеме нет.

---

## 11. Профориентационный тест и рекомендации

- **Маршрут:** `/discover` → `frontend/src/features/prof-test/api.ts:loadProfTestData`: `loadCatalog` + `listStudyPlans` + `fetch("/data/prof-test-profile-snapshot.json")` + `getTaxonomy("bmstu-subject-domain-16","v1")`.
- **Проверки согласованности:** snapshot `schema_version=2`, `release_key` должен совпасть с `catalog.release.release_key` (иначе `AcademicReleaseMismatchError`), `taxonomy_key/version` фиксированы, `program_count/selected_plan_count/unavailable_program_count/total_curriculum_rows` сверяются с API и выбранными планами; `selectedPlans` = последние verified-планы (в публичном snapshot v1.0.1: 152 программы, 130 selected plans, 22 unavailable, 14 916 строк, 9 330 classified, 13 080 assigned, 3 750 review; checked-in bundle при этом содержит 127 parsed/25 unavailable — P-21).
- **Ответы:** `src/features/prof-test/session.ts` — `sessionStorage["andromeda.prof-test.session.v1"]`, версия 1, привязка к `releaseKey`; хранятся только интересы/активность/avoid/comparisons, не академические записи и не рейтинг; лимит 32768 байт.
- **Рекомендации:** `frontend/src/features/prof-test/model.ts` — детерминированный расчёт в браузере по профилям (категории/часы); серверный endpoint не считает рекомендации.
- **Сохранение результата (v1.0.1):** `frontend/src/features/prof-test/result-share.ts:saveProfTestResult` → `POST /api/v1/prof-test/results` (opaque token 43 символа + snapshot ≤48 КБ, тело ≤64 КБ) → `ProfTestResultService` → `SQLAlchemyProfTestResultRepository` → SECURITY DEFINER `prof_test_saved_result_create` → `prof_test_saved_results` (SHA-256 токена, payload JSONB, payload_sha256, release_key, created_at; таблица недоступна ролям). Восстановление — `POST /api/v1/prof-test/results/resolve`; токен в URL fragment. Нет delete/expiry/rate limit; release_key/payload ссылки не проверяются FK (P-26..P-28, P-32).
- **Важное расхождение (P-21):** публичный snapshot `v1.0.1` имеет `release_key = bmstu-2026:8431e244...:bmstu-2026-bundle-v5` (130 планов/22 unavailable), а импорт checked-in `backend/data/bmstu-2026` даёт `bmstu-2026:296d966d...:bmstu-2026-bundle-v5` (127 parsed/25 unavailable); `loadProfTestData` падает fail-closed до перегенерации snapshot скриптом `frontend/scripts/generate-prof-test-profile-snapshot.mjs`.

---

## 12. Административные операции и управление выпусками

| Операция | Точка входа | Таблицы/эффект |
|---|---|---|
| Миграция схемы | `academic-data db upgrade` (`cli.py:run_database_upgrade`) → `upgrade_to_head()` (`migration_runner.py`) | DDL Alembic, `academic_data_alembic_version`, `migration_audit` |
| Проверка БД | `academic-data db check` | чтение `active_data_release`, `data_releases`, `academic_data_alembic_version` |
| Валидация/импорт bundle | `academic-data bundle validate|import --dry-run|--commit` | см. §1 |
| Модерация | `andromeda-bmstu ingest stage/diff/review-template/review/validate/dry-run/commit` | proposals/proposals_events/revisions/evidence + release |
| Откат выпуска | CLI/application release lifecycle (`release_lifecycle.py:rollback_release`) | `active_data_release`, `release_activation_events`, Directus refresh |
| Импорт классификации | `python -m andromeda_api.application.classification.importer ...` (`classification/importer.py`, `repositories/classification.py:persist_classification_batch`) | `subject_classification_runs`, `subject_classifications` (append-only) |
| Directus metadata | `backend/platform/directus/metadata/apply_metadata.py` (operator connection, local guarded) | только `directus_meta` |
| Публичный API (академический) | FastAPI `backend/services/api/src/andromeda_api/main.py:app`; роутер `routers/v1.py`; зависимости `dependencies/queries.py` | только SELECT в repeatable-read транзакции |
| Сохранение результата профтеста | `POST /api/v1/prof-test/results`, `/resolve` (`routers/prof_test_results.py`) | SECURITY DEFINER create/resolve → `prof_test_saved_results`; токен только в теле |
| Редактор сайта | `backend/services/site-editor/` (Starlette+SQLAdmin; single-admin) | SQLite `state` (draft/published/previous) вне academic DB; `/data/site-content.json` |
| SQLAdmin | `backend/services/sqladmin/` (single-admin, read-only) | SELECT из 10 views `academic_read`; роль `andromeda_sqladmin` |

**Проверенные факты по административным ограничениям:** OpenAPI содержит 29 путей (27 GET + 2 POST prof-test); HTTP-маршрутов записи академических данных нет; модерация — CLI/use cases; site-editor/sqladmin — отдельные single-admin сервисы вне публичного API; DDL-права у миграционной роли, runtime-роль не имеет DDL и DML канонических таблиц (DML только 4 proposal-таблицы). Документация `v1.0.1` ошибочно всё ещё заявляет GET-only (P-29).

---

## 13. Чтение API (сквозной путь)

`backend/services/api/src/andromeda_api/dependencies/queries.py` создаёт соединение и read-only `REPEATABLE READ` транзакцию (см. `backend/services/api/src/andromeda_api/main.py`, `application/ports.py`); `AcademicDataQueries` (`application/queries.py`) вызывает `SQLAlchemyAcademicDataReadRepository` (`backend/packages/db/src/andromeda_db/repositories/read_repository.py`), который:
- читает `active_data_release` + `data_releases` (только committed + reconciliation passed/passed_with_gaps);
- фиксирует `_release_id` на время запроса (все чтения с `release_id = active`);
- для каждого ответа подтягивает `source_evidence` через bridge-таблицы (`EVIDENCE_BRIDGES`, 29 таблиц), manual review open (`manual_review_items.status='open'`), subject classifications;
- пагинация `external_key > cursor` (limit 1..100), возвращает `release_key` в `page`.
- Не отдаёт `source_observations.payload`, proposal-таблицы, rule packs, `catalog_courses` отдельным маршрутом (метод `program_courses` в queries.py не имеет HTTP-маршрута в `v1.py`/OpenAPI).
- Проф-test POST-маршруты вынесены из read-only академического пути: запись/чтение идёт через SECURITY DEFINER функции с проверкой server identity, statement_timeout и SHA-256 токена; таблица `prof_test_saved_results` не имеет FK к академическим таблицам.

---
