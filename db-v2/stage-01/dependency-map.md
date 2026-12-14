# Stage 01 — Карта зависимостей (публичная редакция)

> Объект: проверенный снимок Андромеды commit `1183cfcdee9e6673824720daddf6d68b12d897a8` (2026-10-27), head `a419d3e81b7c`.
> В публичной версии `artemnoor/andromeda` `v1.0.1` структура разделена на `backend/` и `frontend/`, добавлены `services/site-editor`, `services/sqladmin` и миграция `d1f4c7a92b60` (см. `PROVENANCE.md`). Детали внутренней инфраструктуры и смежных систем в публичную карту не включены.

## 1. Пакеты и направление зависимостей

| Пакет/каталог снимка | Ответственность | Зависит от | Границы |
| --- | --- | --- | --- |
| `domain/` (`andromeda-ontology`) | семантика онтологии, статусы/правила предложений, порты репозиториев, авторизация | стандартная библиотека / pydantic | без FastAPI, SQLAlchemy, Directus, ingestion |
| `packages/contracts/` (`andromeda-contracts`) | версионированные HTTP DTO `/api/v1` | pydantic | без роутеров и БД |
| `packages/release-bundles/` (`andromeda-release-bundles`) | безопасное чтение/валидация bundle (каталог/ZIP), проверка путей и персональных полей | стандартная библиотека | без API, БД, ORM, ingestion |
| `packages/db/` (`andromeda-db`) | SQLAlchemy-модели (81 таблица), репозитории чтения/публикации/предложений/жизненного цикла/классификации, Alembic (16 ревизий) | SQLAlchemy, Alembic, psycopg, `domain` (порты) | без FastAPI и ingestion |
| `services/ingestion/` (`andromeda-ingestion`) | BMSTU capture/parse/normalize/candidates/diff/review materialization, parser CLI (`andromeda-bmstu`), отложенный HSE-адаптер | `domain`, `contracts`, `release-bundles` | без API/БД/FastAPI/SQLAlchemy (проверяется `tests/test_import_boundaries.py`) |
| `services/api/` (`andromeda-api`) | FastAPI read-only `/api/v1`, application services (`queries`, `publication`, `proposals`, `operations`, `classification`, `importer`), CLI `academic-data` | `domain`, `contracts`, `db`, `release-bundles`, FastAPI | без импорта ingestion |
| `services/ingestion-cli/` | композиция parser CLI и proposal/publication use cases (`andromeda-bmstu`) | `services/api`, `services/ingestion`, `release-bundles` | без собственной SQL/ORM-реализации |
| `platform/directus/metadata/` | metadata-манифесты и ограниченный applier для `directus_meta` | Directus HTTP API, psycopg (operator connection) | без записи в канонические таблицы |
| `apps/web-react-poc/` | React-сайт (React 19, React Router, Vite, TypeScript, openapi-fetch) | `/api/v1` HTTP, snapshot профтеста, внешний сборщик аналитики (опционально) | без прямого доступа к БД |
| `apps/web/` | исходный vanilla multi-page frontend и Node-прокси | `/api/v1` HTTP | без прямого доступа к БД |

Границы импортов проверяются тестом `tests/test_import_boundaries.py` (AST для обычных и literal lazy-импортов) и subprocess-тестом парсера без API/DB/FastAPI/SQLAlchemy. Alembic `check` фиксирует предупреждение о цикле FK `proposals ↔ proposal_revisions` (не ошибка).

## 2. API → application → repository → таблицы

Источник: `services/api/src/andromeda_api/routers/v1.py`, `application/queries.py`, `packages/db/src/andromeda_db/repositories/read_repository.py`, `apps/web-react-poc/openapi.json` (27 путей, 46 схем).

| Endpoint (`/api/v1`) | Метод queries | Основные таблицы (чтение) |
| --- | --- | --- |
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

Методы `queries.py` без отдельного HTTP-маршрута: `program_courses` (`catalog_courses`), `admission_documents`, `source_artifacts`, `source_evidence`, `manual_review_summary`. Таблицы `catalog_courses`, `admission_documents`, `admission_document_pages`, `admission_result_sources`, `source_observations` доступны через БД/Directus/внутренние сервисы. `proposals`, `proposal_*`, `rule_*`, `subject_classification_runs` не отдаются публичным API.

## 3. Frontend → API и локальное состояние

| Маршрут / компонент React (`apps/web-react-poc`) | API / данные | Локальное состояние |
| --- | --- | --- |
| `/` | `loadCatalog` (`/release`, `/programs`, `/directions`, `/departments`) | — |
| `/discover` | `loadCatalog`, `listStudyPlans`, `/data/prof-test-profile-snapshot.json`, `/subject-taxonomies/bmstu-subject-domain-16/v1` | `sessionStorage["andromeda.prof-test.session.v1"]` (привязка к release_key) |
| `/programs` | `loadCatalog`, клиентский поиск по подстроке | `localStorage["andromeda.favorites.v1"]`, `["andromeda.compare.v1"]` (не более 3 программ, миграция прежних ключей) |
| `/programs/:slug` | `loadCatalog`, `getProgramAdmission` (`/campaigns`, `/offerings`, `/calendar`, `/requirements`, `/competition-pools`, `/place-quotas`, `/statistics`, `/tuition`), `getStudyPlans`, `getStudyPlanItems`, `getTaxonomy`, повторный `/release` | favorites/compare |
| `/compare` | `loadProgramComparison`: каталог, admission, планы, дисциплины, таксономия, `/release` до и после загрузки | выбранные программы в localStorage |
| `/feedback` | внешние ссылки Telegram/VK | — |
| все страницы | опциональная отправка событий во внешний сборщик аналитики при настроенном идентификаторе; opt-out в localStorage | `localStorage["andromeda.analytics.visitor.v1"]` |

Сетевые предохранители `shared/api/client.ts`: `PAGE_SIZE=100`, `MAX_PAGES=500`, `REQUEST_TIMEOUT_MS=15_000`; каждая страница содержит `release_key`; смешение выпусков → `AcademicReleaseMismatchError`; ошибки live API не подменяются демо-данными (демо только по явному `?data=demo` в vanilla `apps/web`). Vanilla-приложение использует те же `/api/v1` контракты через Node-прокси.

## 4. Пишущие пути → таблицы

| Компонент/функция | Таблицы записи | Условия/ограничения |
| --- | --- | --- |
| `publish_projection` (`release_publication.py`) | `import_batches`, `data_releases`, `data_release_bundle_artifacts`, канонические таблицы, bridges, `source_*`, `active_data_release`, `release_activation_events` | проверка schema head `a419d3e81b7c`, advisory lock, base check, идемпотентность; trigger refresh Directus; публикация proposals в той же транзакции |
| `reconcile_release_projection` | staging-выпуск (пересборка строк проекции) | только не-committed release |
| `ProposalApplicationService` / `SQLAlchemyProposalRepository` | `proposals`, `proposal_revisions`, `proposal_evidence_refs`, `proposal_events` | CAS version, переходы статусов, append-only история; HTTP-записи нет |
| `proposal_workflow` (`andromeda-bmstu`) | те же + вызов `publish_reviewed_bundle` | доверенный локальный CLI-оператор |
| `release_lifecycle.rollback_release` | `active_data_release`, `release_activation_events` | expected active + verified digest цели |
| `release_lifecycle.adopt_legacy_archive` | `data_release_bundle_artifacts` | точный digest, append-only |
| `migration_runner.upgrade_to_head` | DDL таблиц/индексов/триггеров/ролей/views + `academic_data_alembic_version`, `migration_audit` | Alembic 16 ревизий, требует PostgreSQL 16 |
| `classification.importer` / `repositories.classification.persist_classification_batch` | `subject_classification_runs`, `subject_classifications` | append-only; проверка digest/полноты запуска |
| `platform/directus/metadata/apply_metadata.py` | только `directus_meta` (operator connection, локальная БД `academic_data_test`/`*_dev`) | Directus API + metadata DDL/DML |
| `directus_read` refresh trigger | 57 таблиц `directus_read.*` | синхронно при изменении `active_data_release` |
| React frontend | в БД не пишет | browser storage + внешняя аналитика |

## 5. Зависимости БД (объекты, роли, расширения)

- **Расширение:** `btree_gist` (используется exclusion constraint `ex_rule_pack_versions_published_scope_period`); 188 функций расширения в `public` не принадлежат Андромеде.
- **Триггеры (19):** `academic_data_guard_committed_fact` (7 таблиц), `academic_data_guard_active_release_state` (`active_data_release`, `data_releases`), append-only триггеры proposal-истории (3 таблицы), классификации/таксономии (4 таблицы), `release_activation_events`, `data_release_bundle_artifacts`, `refresh_directus_read_model` (на `active_data_release`).
- **Роли (4):** `andromeda_api_readonly` (NOLOGIN), `andromeda_api_runtime` (LOGIN, член read-only), `andromeda_directus_readonly` (NOLOGIN), `andromeda_directus_runtime` (LOGIN, член read-only, CREATE на `directus_meta`). Права описаны в миграциях `f4b19a7c2d61`, `71d8c4a29f30`, `7c2a16df09b4`, `c7e2b4a91d63`.
- **Схемы:** `public` (82 таблицы), `academic_read` (57 security_barrier views), `directus_read` (57 материализованных проекций), `directus_meta` (метаданные Directus).
- **Связь с активацией:** триггер `refresh_directus_read_model` синхронно копирует 57 таблиц в транзакции смены `active_data_release`; ошибка триггера откатывает активацию.

## 6. Внешние источники и зависимости (без внутренних деталей)

| Категория | Использование | Примечание |
| --- | --- | --- |
| Официальные источники МГТУ (каталог, приказы, PDF учебных планов, страницы стоимости, приложение о местах) | ingestion capture/parse, `data/bmstu-2026` | живые запросы ограничены политиками захвата; в проверке использованы сохранённые/нормализованные данные |
| Внешний сервис классификации предметов | CLI классификации | требует ключ через переменную окружения; ключи в репозиторий не входят |
| PostgreSQL 16 | сервис/БД | локальные проверки выполнялись на PG17 с диагностическим обходом проверки версии |
| Docker Compose PostgreSQL 16 + опциональный Directus | локальная разработка/интеграция | runtime Directus не проверялся |
| Внешний сборщик аналитики | опционально из React | не входит в публичный репозиторий; адрес и учётные данные не публикуются |
| Публичный репозиторий продукта `artemnoor/andromeda` | источник для сверки происхождения | `v1.0.1` новее проверенного снимка |

## 7. Тестовые и инфраструктурные зависимости

- Python workspace: `testpaths = ["tests", "services/api/tests"]`, marker `integration` требует выделенную локальную PostgreSQL 16 `academic_data_test`; `ACADEMIC_DATA_ENV=test` запрещает иные БД/хосты.
- Baseline на проверенном снимке: Python 3.14.6 `.venv`, `pytest -q` → 181 passed, 29 skipped, 1 warning (skips: PG16/Directus integration).
- Node: React Vitest 5.0.3 (`npm test` → 180 passed, 22 files); vanilla `node --test` → 23 passed. Playwright e2e не запускался (нужен полный стек/браузеры/PG16).
- CI: `.github/workflows/ci.yml` (в публичной версии `v1.0.1` — обновлённые пути `backend/`/`frontend/`; в аудите не запускался).
