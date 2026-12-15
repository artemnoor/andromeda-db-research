# Дельта-аудит: проверенный снимок `1183cfc` → публичная Андромеда `70d780f` (`v1.0.1`)

> **Объект дельта-аудита:** `https://github.com/artemnoor/andromeda`, ветка `main`, commit `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (тег `v1.0.1`, 2026-12-12), 17 Alembic-миграций, head `d1f4c7a92b60`.
> **База сравнения:** чистый архив проверенного снимка `1183cfcdee9e6673824702daddf6d68b12d897a8` (2026-10-27), 16 миграций, head `a419d3e81b7c` (без незакоммиченных frontend-изменений рабочего дерева).
> **Ограничение:** публичный репозиторий содержит консолидированную историю (1 коммит); commit `1183cfc` в ней отсутствует, поэтому сравнение выполнено по файлам/содержимому с учётом перемещения каталогов, а не `git diff`.

## 1. Методика сравнения

1. Из локального снимка `1183cfc` получен чистый архив (`git archive`), публичный репозиторий склонирован на `70d780f` (только отслеживаемые файлы; `.git`, `.venv`, `build`, `__pycache__`, `*.egg-info`, `.pytest_cache`, `.env` исключены).
2. Учтено перемещение каталогов: `services/*`, `packages/*`, `domain/*`, `platform/*`, `tests/*`, `data/*`, `infra/*` → `backend/...`; `apps/web-react-poc/*` → `frontend/*` (с подкаталогами `src`, `public`, `app`, `tests`, `scripts`, `benchmark-results`); `apps/web/*` → `frontend/legacy/*`; `docs/*` сохранён с реорганизацией.
3. Файлы сравнивались по SHA-256; для JSONL/текстов дополнительно выполнялась нормализация CRLF→LF.
4. Для схемы выполнены: статическое сравнение 17 миграций и ORM; развёртывание PostgreSQL 16.12 с нуля; миграции до `d1f4c7a92b60`; `alembic`/`db check`; извлечение `information_schema`/`pg_catalog`; сверка ORM/БД; импорт checked-in bundle; SQL-диагностика; проверка ролей/прав; тесты.
5. Проверялись также документация, OpenAPI, frontend, ingestion, новые сервисы, тесты и данные bundle/snapshot. Непроверенные области перечислены в конце.

## 2. Сводка изменений репозитория

| Показатель | Значение |
| --- | --- |
| Файлов в старом снимке (без `.ai-factory`) | 720 |
| Файлов в публичной `v1.0.1` | 737 |
| Содержимое совпадает (с учётом переноса путей) | 502 |
| Содержимое изменено | 137 |
| Файлы/каталоги, отсутствующие в публичной версии (включая `.ai-factory`, удалённые внутренние/инфраструктурные файлы) | 81 |
| Новые файлы в публичной версии | 98 |
| Миграции Alembic | 16/16 без изменений + `d1f4c7a92b60` = 17 |
| Новые production-файлы backend (без тестов/данных) | 26, в т.ч. миграция, ORM-модель, репозиторий, 5 файлов prof-test API, 7 файлов site-editor, 6 файлов sqladmin, `classification/repair.py`, `operations/academic_release.py` |
| Новые/изменённые тесты backend | 6 новых тестовых файлов + 5 изменённых; новые PDF-фикстуры |
| Данные `backend/data/bmstu-2026` | 35/35 файлов присутствуют; 29 JSONL + `validation_report.json` идентичны после CRLF→LF; изменены только ссылки в `README.md`/`report.md` |

**Важно:** несмотря на отличия байтов JSONL (в старом архиве CRLF, в публичном — LF), **содержимое данных одинаково** после нормализации переводов строк. Из-за этого изменился digest bundle: старый `1b44c9ec…` → новый `296d966d…`. Утверждение первоначальной редакции `PROVENANCE.md` о том, что публичный bundle содержит другие данные (21 918 записей/498 артефактов), **ошибочно**: 21 918/498 — устаревшие значения `validation_report.json`, а не фактические данные (см. P-30).

## 3. Схема БД и ORM

| Объект | `1183cfc` / `a419d3e81b7c` | `70d780f` / `d1f4c7a92b60` | Изменение |
| --- | --- | --- | --- |
| public base tables | 82 | 83 | +`prof_test_saved_results` |
| public columns | 727 | 733 | +6 колонок |
| constraints | 575 (82 PK, 192 FK, 185 UNIQUE, 115 CHECK, 1 EXCLUDE) | 582 (83 PK, 192 FK, 185 UNIQUE, 121 CHECK, 1 EXCLUDE) | +7 (1 PK + 6 CHECK) |
| indexes public | 339 | 340 | +1 PK-индекс |
| triggers non-internal public | 19 | 19 | без изменений; на новой таблице триггеров нет |
| custom functions public | 7 | 9 | +`prof_test_saved_result_create`, `prof_test_saved_result_resolve` |
| app roles | 4 | 4 | без изменений; права на новую таблицу отозваны, EXECUTE функций — только `andromeda_api_runtime` |
| migrations | 16 | 17 | +`d1f4c7a92b60` (down_revision `a419d3e81b7c`, 2026-11-29) |
| academic_read views / directus_read tables | 57 / 57 | 57 / 57 | без изменений (новая таблица намеренно не входит в публичные проекции) |
| ORM-модели | 81 таблица | 82 таблицы (+`ProfTestSavedResultModel`) | новая модель в `backend/packages/db/src/andromeda_db/models/prof_test_results.py` |
| `SERVICE_SCHEMA_HEAD` | `a419d3e81b7c` | `d1f4c7a92b60` | обновлён `revisions.py` |

### Новая миграция `d1f4c7a92b60_add_prof_test_saved_results`

- Таблица `prof_test_saved_results`: `token_sha256 text PK`, `schema_version integer NOT NULL`, `release_key text NOT NULL` (CHECK length 1..512), `payload jsonb NOT NULL` (CHECK object, `pg_column_size <= 65536`), `payload_sha256 text NOT NULL` (CHECK hex 64), `created_at timestamptz NOT NULL DEFAULT now()`. 6 CHECK/PK ограничений, 0 FK. Владелец — migration role; `REVOKE ALL` у PUBLIC и всех app/Directus-ролей.
- `prof_test_saved_result_create(text, jsonb, text) RETURNS text`: SECURITY DEFINER, `SET search_path = pg_catalog, pg_temp`; валидирует hex-формат SHA-256, объект payload и `schema_version >= 1`; `INSERT ... ON CONFLICT (token_sha256) DO NOTHING`; возвращает `created` / `existing` (при совпадении `payload_sha256`) / `conflict`. **Не пересчитывает** `payload_sha256` и не проверяет его соответствие payload (P-32).
- `prof_test_saved_result_resolve(text) RETURNS jsonb`: SECURITY DEFINER, возвращает payload по `token_sha256` или NULL; проверяет hex-формат токена.
- `EXECUTE` выдан `andromeda_api_runtime`; `PUBLIC` и `andromeda_api_readonly`/`andromeda_directus_*` не имеют EXECUTE; таблица недоступна runtime напрямую (проверено на PG16: SELECT/INSERT/DELETE=false).
- Фактические имена CHECK-ограничений в PG16 отличаются от объявленных в миграции/модели из-за naming convention: например, `ck_prof_test_saved_results_ck_prof_test_saved_results_b_1e8c` вместо `ck_prof_test_saved_results_bounded_payload`. Функционально допустимо, но схема-инвентаризация фиксирует фактические имена (см. `schema-inventory.csv`, `schema-columns.csv`).
- Таблица не входит в release projection, не имеет FK к `data_releases`/каталогу и не обновляется триггером `refresh_directus_read_model`.

### ORM ↔ фактическая схема

- `ProfTestSavedResultModel` соответствует новой таблице по имени/колонкам/nullable/PK; `alembic check`/ORM-сверка не выявили расхождений (кроме служебной `academic_data_alembic_version` вне ORM).
- Миграции 16/16 побайтно совпадают, но это не доказывает неизменность остальной архитектуры: изменены репозитории публикации/классификации, API, ingestion, frontend, добавлены сервисы и тесты.

## 4. Изменения бизнес-логики и API

1. **Новые HTTP-маршруты (POST):**
   - `POST /api/v1/prof-test/results` — сохранить/повторно сохранить снимок результата по opaque-токену; ответ `{status: created|existing}`; ошибки 409 при конфликте токена, 422 при невалидном snapshot, 413 при теле >64 КБ, 415 non-JSON.
   - `POST /api/v1/prof-test/results/resolve` — получить снимок по токену; 404 при отсутствии.
   - Оба ответа имеют `Cache-Control: no-store`, `Pragma: no-cache`, `X-Robots-Tag: noindex, nofollow, noarchive`, `Referrer-Policy: no-referrer`; токен передаётся только в теле JSON, не в URL. Фронтенд кладёт токен в URL fragment (`/discover#result=<token>`) и sessionStorage.
   - Публичный `openapi.json` теперь содержит 29 путей (2 POST + 27 GET), но документация по-прежнему называет API GET-only (P-29).
2. **Валидация снимка профтеста:** строгая Pydantic-модель `ProfTestResultSnapshot` (schemaVersion=1, releaseKey ≤512, answers/preferences/recommendations ≤5/otherPrograms ≤200, programKey ≤128 и т.д.); `canonical_payload` считает SHA-256 канонического JSON; `MAX_REQUEST_BYTES=64 KiB`, `MAX_SNAPSHOT_BYTES=48 KiB`; токен — 32 случайных байта base64url (43 символа), на сервере только SHA-256.
3. **Frontend (`frontend/`):** React Router/зависимости обновлены; добавлены shared-result UI/логика (`result-share.ts`, `saved-result-view.tsx`), сохранение результата по токену, проверка release_key/счетчиков профиля в `prof-test/api.ts` (fail-closed). `frontend/legacy/` — прежний vanilla frontend, сохранён.
4. **Публикация и классификация:** `release_publication.py` расширен проверкой/публикацией verified classification batch внутри транзакции публикации; `repositories/classification.py` — latest facts/repair/digest-проверки; `application/classification/repair.py`; `application/operations/academic_release.py` — сборка verified classification для релиза. Это уменьшает риск рассинхронизации классификации и релиза (в historical v3 они были раздельными), но новых таблиц классификации не добавлено.
5. **Ingestion:** изменения в capture/parser curriculum/tracer/normalizer (`workload_scope`, `is_choice_group`, `source_page`, `course_block`, `source_part`, работа с меткой «Направленность», DAM-хост для PDF), `andromeda_parser/bundle.py`; добавлены тесты/PDF-фикстуры. Данные checked-in bundle при этом нормализованно не изменились.
6. **Новые сервисы:**
   - `backend/services/site-editor/` — отдельное приложение (Starlette + SQLAdmin) с single-admin логином (scrypt-verifier, session cookie, `__Host-` cookie, https_only, same_site strict, max_age 3600), редактирует контент сайта в SQLite (`STATE_DIRECTORY/content.sqlite3`, таблица `state`: id/revision/draft/published/previous), публикует `/data/site-content.json`; **не** редактирует академические данные. В публичном repo отсутствует обязательный `defaults.json` (P-31); тестов сервиса нет.
   - `backend/services/sqladmin/` — отдельное read-only приложение для операторов (TrustedHost localhost/127.0.0.1, single-admin логин, `default_transaction_read_only=on`, роль `andromeda_sqladmin` с SELECT на 10 views `academic_read`); не входит в публичный API/сайт; тестов нет.
   - Роли/права новых сервисов задаются внешними SQL/credentials-скриптами (`provision_academic.py`, `read_access.sql`, `rotate_credentials.py`), требуют systemd credentials вне repo.
7. **Документация:** `backend/README.md`, `docs/architecture/*`, `docs/api/*`, `docs/operations/*` в основном перенесены/сокращены, но не отражают d1f4c7a92b60, POST prof-test, `site-editor`/`sqladmin`, остаются датированными 2026-10-09 (P-29).

## 5. Данные, bundle и snapshot

| Артефакт | `1183cfc` (аудит) | `70d780f` (`v1.0.1`) | Вывод |
| --- | --- | --- | --- |
| `data/bmstu-2026` JSONL (28 файлов) | 22 024 строки; `source_artifacts.jsonl` 551 | 22 024 строки; 551 | Содержимое идентично после CRLF→LF |
| `validation_report.json` | 21 918 записей / 498 артефактов (stale) | те же 21 918 / 498 (stale) | Не соответствует фактическому validate (22 024 / 551); P-30 |
| CLI bundle validate | 0 errors, 1 warning, digest 1b44c9ec… (CRLF) | 0 errors, 1 warning, digest 296d966d… (LF) | OK; digest изменился из-за переводов строк |
| Bundle dry/import | release key `…1b44c9ec…` | release key `bmstu-2026:296d966d…:bmstu-2026-bundle-v5` | На PG16 импорт commit успешен |
| Snapshot профтеста | 152/127/25, 14 520 строк; release_key `4a904806…` | 152/130/22, 14 916 строк; release_key `8431e244…` | Snapshot v1.0.1 новее checked-in bundle; release_key не совпадает (P-21), 130 планов vs 127 parsed |
| `admission_statistics` / `historical` в БД | historical v3: 311/783 | current bundle: 318/889 | +7/+106; score NULL 93/318 (29.25%), min NULL 136/889 (15.30%) |
| source artifacts сохранены | historical v3: 458 saved; текущий v5: 0 saved (551 omitted/not_captured) | current: 523 omitted_by_user_request + 24 privacy + 4 not_captured | Санитизация bundle, не потеря historical copy |
| classification | historical v3: 14 915 фактов, 4 240 needs_review | current import: 0 (classification не входит в bundle); snapshot v1.0.1: 14 916/3 750 review | Требуется отдельный импорт classification для проверки текущего релиза |

**Проверка импорта на PG16.12:** чистая БД `academic_data_audit_dev` → `academic-data db upgrade` до `d1f4c7a92b60` → `bundle import --commit` → release `bmstu-2026:296d966d…:bmstu-2026-bundle-v5`, `reconciled=true`, `manual_review_count=560`. Проверка ролей: `andromeda_api_runtime` SELECT 65 public tables, DML только на 4 proposal-таблицах, EXECUTE двух prof-test функций; таблица `prof_test_saved_results` недоступна. Проверки идемпотентности/тестов см. `current-test-results/`.

## 6. Что изменилось в выводах Stage 01

| Вывод/проблема | Статус после дельта-аудита |
| --- | --- |
| P-01 (неполная неизменяемость) | Сохраняется; уточнено: 57 из 67 release_id таблиц без guard; P0→P1 (CONFIRMED_RISK), т.к. runtime-роль не имеет DML канонических таблиц. |
| P-04 (двойной учёт мест) | Сохраняется как риск для внешних потребителей; текущий React/vanilla UI не воспроизводит ошибку; P0→P1 (CONFIRMED_RISK). |
| P-05 (provenance) | Уточнено: 104/940 пулов без bridge, все 19 266 evidence имеют locator (0 пустых), quoted_fragment отсутствует, все 551 артефактов omitted/not_captured; P0→P2. |
| P-06 (дубли кодов) | Переклассифицировано в DOMAIN_PROPERTY/P3: код не уникален намеренно; систематического ошибочного использования как ID не найдено (локальные legacy-fallback отмечены). |
| P-07 (неразрешённые ссылки) | Сохраняется: 21/127 unresolved, 4 без department, 560 open review, 152 relation_type NULL, 13 chair_name; P0→P1. |
| P-08 (классификация) | Уточнено: 4 240/14 915 (28,43%) needs_review в historical v3; разные категории одноимённых дисциплин не обязательно ошибка; текущий bundle не содержит классификацию; P1→P2. |
| P-09 (темпоральность) | Уточнено: интервалы не заполнены, но история релизов сохраняется; отсутствие интервалов — архитектурное ограничение, не потеря истории; P0→P2. |
| P-10, P-11, P-13, P-15, P-16, P-17, P-18 | Переклассифицированы в ARCHITECTURAL_LIMITATION, P2 (часть с P1→P2); основания — в problem-register.csv. |
| P-14, P-19 | Актуализировано: публичный API больше не GET-only (POST prof-test), добавлены single-admin site-editor/sqladmin; академическая модерация остаётся CLI/CSV; P2. |
| P-20 (PG16) | Закрыто проверкой на PostgreSQL 16.12 (миграции, импорт, тесты, диагностика); осталось архитектурное требование PG16; P3. |
| P-21 (snapshot mismatch) | Сохраняется в v1.0.1: 8431e244… vs 296d966d…, 130 планов vs 127 parsed; P1 CONFIRMED_DEFECT. |
| P-22 (неполнота данных) | Числа исправлены: v3 score NULL 86/311 (27,65%), заполнено 225; current 93/318 (29,25%); historical min NULL 136/889; P1. |
| P-25 (клиентская логика) | Сохраняется; prof-test endpoints только сохраняют/читают снимок, рекомендации по-прежнему клиентские; P1→P2. |
| Новое: P-26..P-32 | lifecycle/retention, release/payload integrity, rate limit, docs drift, validation_report mismatch, site-editor defaults.json, DB trust to payload_sha256. |
| P-33 (новая, P1) | Stale test expectations: `test_commit_is_idempotent_and_failed_activation_rolls_back` падает на PG16 из-за 311/783/498/19153/23020 vs 318/889/551/19266/23186; второй FAIL полного прогона был OSError No space left on device и прошёл при повторе. |

## 7. Что не проверено / ограничения дельта-аудита

- Production-БД, production release key/digest, backup/restore, RPO/RTO не проверялись.
- Directus runtime/HTTP smoke не запускался; проверены права/структура через БД/тесты.
- Playwright e2e, сборка/запуск frontend с живым API, визуальная проверка не выполнялись (unit-тесты frontend запускались отдельно, см. current-test-results).
- `site-editor`/`sqladmin` не запускались (нет systemd credentials/внешних зависимостей/`defaults.json`); проверены статически.
- Классификация для текущего bundle не импортировалась (в bundle её нет); DQ65/DQ66 на текущем импорте пусты.
- Публичная история консолидирована в 1 коммит; сравнение файловое, по путям/хэшам; мелкие переименования/перемещения вне очевидных префиксов могли быть классифицированы как removed+new.
- `frontend/` изменён существенно (редизайн/новые компоненты/тесты); аудит проверял влияние на данные/API/бизнес-правила, а не полный UX-аудит.
- Один интеграционный тест PG16 падает из-за устаревших ожиданий (P-33); полный прогон 299 тестов зафиксирован в `current-test-results/` (см. итоговый статус).
