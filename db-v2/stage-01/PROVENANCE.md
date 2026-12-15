# Происхождение исходного кода и версии данных

## 1. Проверяемый публичный продукт (`v1.0.1`)

- **Репозиторий:** `https://github.com/artemnoor/andromeda` (публичный).
- **Ветка/коммит:** `main` `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`, тег `v1.0.1`, 2026-12-12.
- **Схема:** 17 Alembic-миграций, head `d1f4c7a92b60`; PostgreSQL 16 (проверено на 16.12); 83 public-таблицы, 733 колонки, 582 ограничения, 340 индексов, 19 триггеров, 9 custom-функций, 4 app-роли, 57 `academic_read` views, 57 `directus_read` таблиц.
- **Структура:** `backend/` (domain, packages/*, services/api, services/ingestion, services/ingestion-cli, services/site-editor, services/sqladmin, platform/directus, tests, data/bmstu-2026) и `frontend/` (React; прежний vanilla — `frontend/legacy/`).
- **Публичная история:** один консолидированный коммит; commit `1183cfc` в публичной истории отсутствует, поэтому сверка выполнена по содержимому файлов/схемы (см. `current-version-delta.md`).

## 2. Исторический проверенный снимок Stage 01 (`1183cfc`)

- **Commit SHA:** `1183cfcdee9e6673824702daddf6d68b12d897a8` (2026-10-27, «publish current Andromeda production application»); чистый архив без незакоммиченных frontend-изменений рабочего дерева.
- **Схема:** 16 миграций, head `a419d3e81b7c`; 81 ORM-таблица, 82 public-таблицы, 727 колонок, 575 ограничений, 339 индексов, 19 триггеров, 7 custom-функций.
- **Bundle снимка:** `data/bmstu-2026`, 22 024 нормализованные записи, 551 source artifact, 560 manual_review; digest `1b44c9ec…` (из-за CRLF в файлах), dry-run release `bmstu-2026:1b44c9ec…:bmstu-2026-bundle-v5`.
- **Snapshot профтеста снимка:** 152/127/25, 14 520 строк, release_key `4a904806…` — не совпадал с digest bundle (P-21).
- **Исторические артефакты:** `historical/snapshot-1183cfc/`; исторические SQL-результаты v3 (`de41afbb52c8`) — `data-quality/`.

## 3. Соответствие `1183cfc` → `70d780f` (`v1.0.1`)

| Аспект | `1183cfc` | `70d780f` (`v1.0.1`) | Вывод |
| --- | --- | --- | --- |
| Миграции | 16, head `a419d3e81b7c` | 17, head `d1f4c7a92b60` | 16/16 файлов миграций идентичны (SHA-256 после LF); добавлена `d1f4c7a92b60_add_prof_test_saved_results` |
| Таблицы/колонки | 82 / 727 | 83 / 733 | +`prof_test_saved_results` (6 колонок, 7 ограничений, 1 индекс, 0 FK) |
| Функции | 7 | 9 | +`prof_test_saved_result_create`, `prof_test_saved_result_resolve` (SECURITY DEFINER; EXECUTE только `andromeda_api_runtime`) |
| ORM | 81 таблица | 82 таблицы | +`ProfTestSavedResultModel`; ORM↔БД совпадает |
| API | 27 GET, `/api/v1` GET-only | 29 путей: 27 GET + 2 POST prof-test | документация ошибочно заявляет GET-only (P-29) |
| Сервисы | API/ingestion/ingestion-cli | +`services/site-editor`, `services/sqladmin` | отдельные single-admin сервисы; `site-editor` без `defaults.json` (P-31) |
| Bundle `backend/data/bmstu-2026` | 35 файлов; JSONL 22 024 строки / 551 artifact | те же 35 файлов; JSONL/validation_report идентичны после CRLF→LF | **данные не изменились**; digest изменился `1b44c9ec`→`296d966d` только из-за переводов строк |
| `validation_report.json` | 21 918 records / 498 artifacts (stale) | те же 21 918 / 498 | не соответствует фактическому validate 22 024/551 (P-30) |
| Snapshot профтеста | 152/127/25, 14 520; `4a904806…` | 152/130/22, 14 916; `8431e244…` | v1.0.1 snapshot новее checked-in bundle (`296d966d…`); mismatch сохраняется (P-21) |
| PG16 | не проверялся (PG17 bypass) | 16.12: миграции/импорт/права/тесты/диагностика | P-20 закрыт; 289 тестов passed, P-33 (stale ожидания), 9 skipped BLOCKED |
| Проблемы | 21 публичная (4 исключены) | 29 публичных (0 P0, 6 P1, 19 P2, 4 P3) | реестр переработан, классификации по новой таксономии, история — `problem-status-delta.csv` |

**Вывод:** `1183cfc` — непосредственный предшественник публичной `v1.0.1` по линии 16 миграций и академического домена, но НЕ полный эквивалент: добавлены новая таблица/функции, POST prof-test API, сервисы site-editor/sqladmin, изменены публикация/классификация/ingestion/frontend/документация. Все выводы Stage 01 в основных файлах относятся к `70d780f` / `d1f4c7a92b60`, кроме явно помеченных historical v3 (`de41afbb52c8`) и audited snapshot (`1183cfc`). Перед Stage 02 дельта-проверка выполнена в объёме, описанном в `current-version-delta.md`; непроверенные области перечислены там и в `OPEN_QUESTIONS.md`.

## 4. Контрольные суммы/воспроизводимость

- `evidence/checksums.sha256` — SHA-256 всех публичных файлов пакета (кроме генерируемых отчётов/манифеста/инструментов).
- `evidence/source-locators.csv` — 35 локаторов ключевых файлов/функций/классов/документов `70d780f`; проверяются `verify_artifacts.py --source-root <andromeda>`.
- `current-test-results/` — журналы PG16-миграций, импорта, тестов, bundle validate/dry-run, snapshot header; `current-diagnostics/` — 39 SQL-диагностик и контрольные тесты.
