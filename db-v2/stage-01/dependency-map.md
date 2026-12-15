# Stage 01 — Карта зависимостей (публичная редакция, `v1.0.1`)

> Объект: публичная Андромеда `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, 17 миграций, head `d1f4c7a92b60`). Исторический снимок `1183cfc` / `a419d3e81b7c` — в `historical/` и `current-version-delta.md`.
> Production и внутренняя инфраструктура не описываются; секреты/`.env` не цитируются.

## 1. Пакеты и направление зависимостей

| Пакет/каталог `v1.0.1` | Ответственность | Зависит от | Границы |
| --- | --- | --- | --- |
| `backend/domain/` (`andromeda-ontology`) | семантика онтологии, статусы/правила предложений, порты репозиториев, авторизация | стандартная библиотека / pydantic | без FastAPI, SQLAlchemy, Directus, ingestion |
| `backend/packages/contracts/` (`andromeda-contracts`) | версионированные HTTP DTO `/api/v1` | pydantic | без роутеров и БД |
| `backend/packages/release-bundles/` (`andromeda-release-bundles`) | безопасное чтение/валидация bundle (каталог/ZIP), проверка путей и персональных полей | стандартная библиотека | без API, БД, ORM, ingestion |
| `backend/packages/db/` (`andromeda-db`) | SQLAlchemy-модели (82 таблицы, включая `prof_test_saved_results`), репозитории чтения/публикации/предложений/жизненного цикла/классификации/prof-test, Alembic (17 ревизий) | SQLAlchemy, Alembic, psycopg, `domain` | без FastAPI и ingestion |
| `backend/services/ingestion/` (`andromeda-ingestion`) | BMSTU capture/parse/normalize/candidates/diff/review materialization, parser CLI, отложенный HSE-адаптер | `domain`, `contracts`, `release-bundles` | без API/БД/FastAPI/SQLAlchemy (проверяется `backend/tests/test_import_boundaries.py`) |
| `backend/services/api/` (`andromeda-api`) | FastAPI `/api/v1` (академические GET + prof-test POST save/resolve), application services (`queries`, `publication`, `proposals`, `operations`, `classification`, `importer`, `prof_test_results`), CLI `academic-data` | `domain`, `contracts`, `db`, `release-bundles`, FastAPI | без импорта ingestion; prof-test POST вынесен из read-only академического пути |
| `backend/services/ingestion-cli/` | композиция parser CLI и proposal/publication use cases (`andromeda-bmstu`) | `services/api`, `services/ingestion`, `release-bundles` | без собственной SQL/ORM-реализации |
| `backend/platform/directus/metadata/` | metadata-манифесты и ограниченный applier для `directus_meta` | Directus HTTP API, psycopg (operator connection) | без записи в канонические таблицы |
| `backend/services/site-editor/` | отдельное служебное приложение: single-admin редактор контента сайта (SQLite) + read-only academic views | Starlette, SQLAdmin, SQLAlchemy, psycopg, markupsafe | вне публичного API/сайта; не пишет academic DB; `defaults.json` отсутствует в публичном repo (P-31) |
| `backend/services/sqladmin/` | отдельное read-only приложение для операторов (SQLAdmin, 10 views `academic_read`) | SQLAdmin, Starlette, SQLAlchemy, psycopg | только localhost/TrustedHost; роль `andromeda_sqladmin` SELECT-only; вне публичного API |
| `frontend/` | React 19 + React Router 7.18.7 + Vite + TypeScript + openapi-fetch; каталог, профтест, сравнение, шаринг результата, PDF | `/api/v1` HTTP, snapshot профтеста, внешний сборщик аналитики (опционально) | без прямого доступа к БД |
| `frontend/legacy/` | исходный vanilla multi-page frontend и Node-прокси | `/api/v1` HTTP | без прямого доступа к БД; `?data=demo` только явно |

Границы импортов проверяются `backend/tests/test_import_boundaries.py` (AST для обычных и literal lazy-импортов) и subprocess-тестом парсера без API/DB/FastAPI/SQLAlchemy. Alembic `check` фиксирует предупреждение о цикле FK `proposals ↔ proposal_revisions` (не ошибка).

## 2. API → application → repository → таблицы

Источник: `backend/services/api/src/andromeda_api/routers/v1.py`, `routers/prof_test_results.py`, `main.py`, `application/queries.py`, `application/prof_test_results.py`, `backend/packages/db/src/andromeda_db/repositories/read_repository.py`, `frontend/openapi.json` (29 путей, 2 POST).

| Endpoint (`/api/v1`) | Метод/сервис | Основные таблицы (чтение/запись) |
| --- | --- | --- |
| `POST /prof-test/results` | `ProfTestResultService.save` → `SQLAlchemyProfTestResultRepository.save` | запись только через `SECURITY DEFINER prof_test_saved_result_create` → `prof_test_saved_results` (таблица недоступна роли) |
| `POST /prof-test/results/resolve` | `ProfTestResultService.resolve` → repository.resolve | чтение через `SECURITY DEFINER prof_test_saved_result_resolve` → `prof_test_saved_results` |
| `GET /health` | readiness | `academic_data_alembic_version`, `active_data_release`, `data_releases` |
| `GET /release` | `release` | `active_data_release`, `data_releases` |
| `GET /directions`, `/directions/{key}` | `directions`, `direction` | `directions`, `universities`, `direction_departments`, `departments`, `direction_evidence` |
| `GET /departments`, `/departments/{key}` | `departments`, `department` | `departments`, `universities`, `direction_departments`, `educational_program_departments`, `department_evidence` |
| `GET /programs`, `/programs/{key}` | `programs`, `program` | `educational_programs`, `directions`, `educational_program_departments`, `departments`, `program_evidence`, `manual_review_items` |
| `GET /programs/{key}/study-plans` | `program_study_plans` | `study_plans`, `educational_programs` |
| `GET /study-plans`, `/study-plans/{key}` | `study_plans`, `study_plan` | `study_plans`, `educational_programs`, `study_plan_evidence` |
| `GET /study-plans/{key}/items` | `curriculum_items` | `curriculum_items`, `subject_classifications`, `subject_taxonomy_categories`, `curriculum_evidence`, `manual_review_items` |
| `GET /campaigns`, `/campaigns/{key}` | `campaigns`, `campaign` | `admission_campaigns`, `campaign_evidence` |
| `GET /campaigns/{key}/offerings` | `campaign_offerings` | `program_offerings`, `directions`, `educational_programs`, `departments`, `competition_pool_offerings`, `competition_pools`, `source_relationships`, evidence |
| `GET /campaigns/{key}/calendar` | `campaign_calendar` | `campaign_calendar_events`, `calendar_event_evidence` |
| `GET /requirements`, `/requirements/{key}` | `requirements`, `requirement` | `admission_requirement_sets`, `admission_requirement_nodes`, `admission_exams`, `offering_requirement_links`, `directions`, `campaigns`, evidence |
| `GET /tuition` | `tuition` | `tuition_assertions`, `directions`, `tuition_evidence` |
| `GET /statistics` | `statistics` | `historical_admission_statistics` / `admission_statistics`, `directions`, `funding_types`, bridges |
| `GET /exams`, `/exams/{key}` | `exams`, `exam` | `admission_exams`, `exam_evidence` |
| `GET /individual-achievements` | `achievements` | `individual_achievement_policies`, `admission_campaigns`, `achievement_evidence` |
| `GET /subject-taxonomies/{key}/{version}` | `subject_taxonomy` | `subject_taxonomies`, `subject_taxonomy_categories` |
| `GET /competition-pools` | `competition_pools` | `competition_pools`, `competition_pool_offerings`, `program_offerings`, `funding_types`, `quota_types`, `departments`, `directions`, bridges |
| `GET /place-quotas` | `place_quotas` | `place_quota_assertions`, `competition_pools`, `funding_types`, `quota_types`, bridges (в данных 0 строк) |
| `GET /data-gaps` | `manual_reviews` | `manual_review_items` (status=open), `manual_review_evidence`, `source_artifacts` |

Методы `queries.py` без отдельного HTTP-маршрута: `program_courses` (`catalog_courses`), `admission_documents`, `source_artifacts`, `source_evidence`, `manual_review_summary`. Таблицы `catalog_courses`, `admission_documents`, `admission_document_pages`, `admission_result_sources`, `source_observations` доступны через БД/Directus/внутренние сервисы. `proposals`, `proposal_*`, `rule_*`, `subject_classification_*` не отдаются публичным API; `prof_test_saved_results` доступна только через две SECURITY DEFINER функции.

## 3. Frontend → API и локальное состояние

| Маршрут / компонент (`frontend`) | API / данные | Локальное состояние |
| --- | --- | --- |
| `/` | `loadCatalog` (`/release`, `/programs`, `/directions`, `/departments`) | — |
| `/discover` | `loadCatalog`, `listStudyPlans`, `/data/prof-test-profile-snapshot.json`, `/subject-taxonomies/bmstu-subject-domain-16/v1`; сохранение/чтение результата `POST /api/v1/prof-test/results` и `/resolve` | `sessionStorage["andromeda.prof-test.session.v1"]` (release_key), `sessionStorage["andromeda.prof-test.result-share.v1"]` (token), URL fragment `#result=<token>` |
| `/programs` | `loadCatalog`, клиентский поиск по подстроке | `localStorage["andromeda.favorites.v1"]`, `["andromeda.compare.v1"]` (≤3 программ, миграция прежних ключей) |
| `/programs/:slug` | `loadCatalog`, `getProgramAdmission` (`/campaigns`, `/offerings`, `/calendar`, `/requirements`, `/competition-pools`, `/place-quotas`, `/statistics`, `/tuition`), `getStudyPlans`, `getStudyPlanItems`, `getTaxonomy`, повторный `/release` | favorites/compare; recent |
| `/compare` | `loadProgramComparison`: каталог, admission, планы, дисциплины, таксономия, `/release` до и после загрузки | выбранные программы в localStorage |
| `/feedback` | внешние ссылки Telegram/VK | — |
| все страницы | опциональная отправка событий во внешний сборщик аналитики при настроенном идентификаторе; opt-out | `localStorage["andromeda.analytics.visitor.v1"]` |

Сетевые предохранители `frontend/src/shared/api/client.ts`: `PAGE_SIZE=100`, `MAX_PAGES=500`, `REQUEST_TIMEOUT_MS=15_000`; каждая страница содержит `release_key`; смешение выпусков → `AcademicReleaseMismatchError`; ошибки live API не подменяются демо-данными (демо только по явному `?data=demo` в `frontend/legacy`). `frontend/legacy` использует те же `/api/v1` контракты через Node-прокси.

## 4. Пишущие пути → таблицы

| Компонент/функция | Таблицы записи | Условия/ограничения |
| --- | --- | --- |
| `publish_projection` (`release_publication.py`) | `import_batches`, `data_releases`, `data_release_bundle_artifacts`, канонические таблицы, bridges, `source_*`, `active_data_release`, `release_activation_events` | проверка schema head `d1f4c7a92b60`, advisory lock, base check, идемпотентность, verified classification batch (если передан); trigger refresh Directus; публикация proposals в той же транзакции |
| `reconcile_release_projection` | staging-выпуск (пересборка строк проекции) | только не-committed release |
| `ProposalApplicationService` / `SQLAlchemyProposalRepository` | `proposals`, `proposal_revisions`, `proposal_evidence_refs`, `proposal_events` | CAS version, переходы статусов, append-only история; HTTP-записи нет |
| `ProfTestResultService` / `SQLAlchemyProfTestResultRepository` | `prof_test_saved_results` (через SECURITY DEFINER) | токен только SHA-256; идемпотентность created/existing/conflict; без delete/expiry/rate limit (P-26..P-28, P-32) |
| `proposal_workflow` (`andromeda-bmstu`) | proposals + вызов `publish_reviewed_bundle` | доверенный локальный CLI-оператор |
| `release_lifecycle.rollback_release` | `active_data_release`, `release_activation_events` | expected active + verified digest цели |
| `release_lifecycle.adopt_legacy_archive` | `data_release_bundle_artifacts` | точный digest, append-only |
| `migration_runner.upgrade_to_head` | DDL таблиц/индексов/триггеров/ролей/views/functions + `academic_data_alembic_version`, `migration_audit` | Alembic 17 ревизий, требует PostgreSQL 16 |
| `classification.importer` / `repositories.classification` | `subject_classification_runs`, `subject_classifications` | append-only; проверка digest/полноты запуска; repair-контур в `application/classification/repair.py` |
| `platform/directus/metadata/apply_metadata.py` | только `directus_meta` (operator connection, локальная БД `academic_data_test`/`*_dev`) | Directus API + metadata DDL/DML |
| `directus_read` refresh trigger | 57 таблиц `directus_read.*` | синхронно при изменении `active_data_release` |
| `site-editor` | SQLite `STATE_DIRECTORY/content.sqlite3: state` (`draft`/`published`/`previous`, `revision`) | single-admin; вне academic DB; публичный JSON `/data/site-content.json` |
| `sqladmin` | не пишет | read-only SELECT 10 views `academic_read`; роль `andromeda_sqladmin` |
| React frontend | в БД не пишет напрямую | `POST /api/v1/prof-test/results` — единственная запись, инициируемая браузером; browser storage + внешняя аналитика |

## 5. Зависимости БД (объекты, роли, расширения)

- **Расширение:** `btree_gist` (exclusion constraint `ex_rule_pack_versions_published_scope_period`); 188 функций расширения в `public` не принадлежат Андромеде.
- **Триггеры (19):** `academic_data_guard_committed_fact` (7 таблиц), `academic_data_guard_active_release_state` (`active_data_release`, `data_releases`), append-only триггеры proposal-истории (3), классификации/таксономии (4), `release_activation_events`, `data_release_bundle_artifacts`, `refresh_directus_read_model` (на `active_data_release`). На `prof_test_saved_results` триггеров нет; доступ ограничен правами и SECURITY DEFINER функциями.
- **Роли (4 app roles):** `andromeda_api_readonly` (NOLOGIN), `andromeda_api_runtime` (LOGIN; SELECT 65 public tables, DML только proposals/proposal_revisions/proposal_events/proposal_evidence_refs, EXECUTE 2 prof-test функций; нет DML на `prof_test_saved_results`), `andromeda_directus_readonly` (NOLOGIN), `andromeda_directus_runtime` (LOGIN, read-only projection + CREATE на `directus_meta`). Права: миграции `f4b19a7c2d61`, `71d8c4a29f30`, `7c2a16df09b4`, `c7e2b4a91d63`, `d1f4c7a92b60`.
- **Схемы:** `public` (83 таблицы), `academic_read` (57 security_barrier views), `directus_read` (57 материализованных проекций), `directus_meta` (метаданные Directus).
- **Связь с активацией:** триггер `refresh_directus_read_model` синхронно копирует 57 таблиц в транзакции смены `active_data_release`; ошибка триггера откатывает активацию.

## 6. Внешние источники и зависимости (без внутренних деталей)

| Категория | Использование | Примечание |
| --- | --- | --- |
| Официальные источники МГТУ (каталог, приказы, PDF планов, стоимость, приложение о местах) | ingestion capture/parse, `backend/data/bmstu-2026` | живые запросы ограничены политиками захвата; в проверке использованы сохранённые/нормализованные данные; DAM-хост допущен только для точного public share |
| Внешний сервис классификации предметов | CLI классификации | требует ключ через переменную окружения; ключи в репозиторий не входят |
| PostgreSQL 16 (16.12) | сервис/БД | проверено на фактическом PostgreSQL 16.12; PG17 не поддерживается штатной проверкой major=16 |
| Docker Compose PostgreSQL 16 + опциональный Directus | локальная разработка/интеграция | Directus runtime/HTTP smoke не проверялся (BLOCKED) |
| Внешний сборщик аналитики | опционально из React | не входит в публичный репозиторий; адрес/учётные данные не публикуются |
| Публичный репозиторий продукта `artemnoor/andromeda` | источник публичной версии | `v1.0.1` / `70d780f` (17 миграций, head `d1f4c7a92b60`) |

## 7. Тестовые и инфраструктурные зависимости

- Python workspace: `testpaths = ["tests", "services/api/tests"]` (запуск из `backend/`), marker `integration` требует выделенную локальную PostgreSQL 16 (`academic_data_test`); `ACADEMIC_DATA_ENV=test` запрещает иные БД/хосты; `PROF_TEST_RESULTS_DATABASE_URL` и `ANDROMEDA_REPAIR_IT_DATABASE_URL` — отдельные одноразовые БД.
- Фактические проверки `v1.0.1` на PG16.12: **299 тестов собрано**; полный прогон 279 passed/18 skipped/2 failed (P-33 stale counts + один OSError No space left on device); повтор упавшего по диску — PASS; 9 skipped запущены отдельно (6 repair + 3 prof-test) — PASS; итого 289 passed, 1 известный дефект P-33, 9 skipped BLOCKED. Детали — `current-test-results/README.md`.
- Frontend `v1.0.1`: React Vitest 5.0.3 — 199 passed (24 files); `frontend/legacy` Node test — 23 passed; Playwright e2e не запускался (BLOCKED).
- Исторический baseline `1183cfc`: Python 181 passed/29 skipped/1 warning; React 180/22 files; vanilla 23 (`evidence/*-baseline.log`).
- CI: `.github/workflows/ci.yml` в `v1.0.1` использует пути `backend/`/`frontend/`; GitHub Actions в аудите не запускались.
