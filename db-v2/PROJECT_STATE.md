# Андромеда DB 2.0 — PROJECT STATE

> Обновляется по мере выполнения этапов. Перед продолжением после сжатия контекста читать вместе с `DECISIONS.md`, `OPEN_QUESTIONS.md` и `stage-01/PROGRESS.md`.

## Текущий этап

**Stage 01 — AS-IS Architecture Audit: финальная доработка завершена (2026-12-15).** Основные артефакты актуализированы для публичной Андромеды `70d780f` / `v1.0.1` (17 миграций, head `d1f4c7a92b60`); исторический снимок `1183cfc` сохранён в `stage-01/historical/snapshot-1183cfc/`. Stage 02 **не начат**. Публикация — ветка `db-v2/stage-01-audit` публичного `artemnoor/andromeda-db-research`; `main` и `stage-01…stage-11` не изменяются; deployment не запускается.

## Происхождение проверенных версий

| Роль | Ревизия / дата | Примечание |
| --- | --- | --- |
| Фундаментальное исследование (этапы 1–11) | `artemnoor/andromeda-db-research`, `main`, commit `7b8a6a3481c65674d7944c58c981c9bf53bad5ea` | 21 класс, 48 гипотез, 87 сценариев; результаты этапов не изменялись; финальные статусы гипотез 25/13/10, первая серия 19/7/22 |
| Публичный продукт `v1.0.1` (основной объект) | `artemnoor/andromeda`, `main`, commit `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`, тег `v1.0.1` (2026-12-12) | 17 Alembic-миграций, head `d1f4c7a92b60`; 82 ORM-таблицы; 83 public-таблицы; PostgreSQL 16.12; `backend/` + `frontend/`; +site-editor, sqladmin; +prof_test_saved_results |
| Исторический проверенный снимок | commit `1183cfcdee9e6673824702daddf6d68b12d897a8` (2026-10-27) | 16 миграций, head `a419d3e81b7c`, 81 ORM, 82 public-таблицы; 16/16 миграций идентичны публичным; артефакты в `stage-01/historical/snapshot-1183cfc/` |
| Локальная безопасная копия v3 | снимок `de41afbb52c8` (2026-10-05) | 76 таблиц, 662 колонки; historical SQL-диагностика (39) в `stage-01/data-quality/` |

## Ключевые факты Stage 01 (актуальная версия `d1f4c7a92b60`)

- **Схема PG16.12:** 4 схемы; 83 public-таблицы; 733 колонки; 582 ограничения (83 PK, 192 FK, 185 UNIQUE, 121 CHECK, 1 EXCLUDE); 340 индексов; 19 триггеров; 9 custom-функций; 4 app-роли; 17 миграций; 57 `academic_read` views; 57 `directus_read` таблиц.
- **Новое в `v1.0.1`:** таблица `prof_test_saved_results` (6 колонок, 7 ограничений, 1 индекс, 0 FK; права ролей отозваны), 2 SECURITY DEFINER функции (`prof_test_saved_result_create/resolve`, EXECUTE только `andromeda_api_runtime`), POST `/api/v1/prof-test/results` и `/resolve` (OpenAPI 29 путей), сервисы `site-editor` (SQLite-контент, single-admin) и `sqladmin` (read-only, 10 views). Документация ошибочно заявляет GET-only (P-29). `defaults.json` отсутствует в публичном repo (P-31).
- **Данные:** checked-in bundle `backend/data/bmstu-2026` — 22 024 JSONL-записи, 551 source artifact, 560 manual_review, digest `296d966d…`; данные идентичны снимку `1183cfc` после CRLF→LF (digest `1b44c9ec…`), но `validation_report.json` устарел (21 918/498, P-30). Snapshot профтеста `v1.0.1`: 152/130/22, 14 916 строк, release_key `8431e244…` — не совпадает с bundle (P-21).
- **Сущности/связи:** 35 логических сущностей (`entities.csv`), 215 связей (192 FK + 23 неявных/логических).
- **Проблемы:** 29 публичных (0 P0, 6 P1, 19 P2, 4 P3): 13 ARCHITECTURAL_LIMITATION, 6 CONFIRMED_RISK, 4 CONFIRMED_DATA_QUALITY_ISSUE, 4 CONFIRMED_DEFECT, 1 AUDIT_LIMITATION, 1 DOMAIN_PROPERTY. Новые: P-26…P-33. 4 внутренние/локальные (P-02,P-12,P-23,P-24) исключены из публичной редакции (`EXCLUDED_MATERIALS.md`).
- **Количественные утверждения:** 75 (`quantitative-claims.csv`): 69 VERIFIED, 5 CORRECTED, 1 VERIFIED_FILE_CONTENT; P-22 исправлена (v3: 86/311 NULL = 27,65%, 225 заполнено; current: 93/318 = 29,25%; historical min NULL 136/889; v3 96/783). P-01 уточнена: 57 из 67 release_id таблиц без guard.
- **Тесты PG16.12:** backend 299 собрано; полный прогон 279 passed/18 skipped/2 failed (P-33 stale 311/783/498 + OSError No space left on device); повтор OSError-теста PASS; 9 skipped отдельно (6 classification repair postgres + 3 prof-test postgres) PASS → 289 passed, 1 дефект P-33, 9 skipped BLOCKED. Frontend React 199/24 files, legacy 23; Playwright e2e BLOCKED.
- **Диагностика:** 39 current SQL на PG16-импорте + historical v3; 15 контрольных тестов (8 PASS, 6 FAIL_KNOWN, 1 partial): выявлены DQ14/DQ21/DQ51/DQ70 и отсутствие release-фильтра. Верификатор усилен и проверен 17 негативными тестами + позитивный контроль; cluster-скрипт проверен 12/12 сценариев.
- **Сопоставление с исследованием:** 87 сценариев (исследование 55/29/2/1; аналитическое соответствие current 59 partial/11 not/10 not checked/7 n/a — не PASS испытаний), 48 гипотез (final 25/13/10; first series 19/7/22). `evidence/research-mapping-summary.json`.

## Ограничения и открытые вопросы

- Production-БД/бэкапы/restore/RPO/RTO не проверялись (P-03, Q-001).
- Directus runtime, Playwright e2e, live DAM/PDF, classification snapshot, profile job — BLOCKED (9 skipped); site-editor/sqladmin не запускались, тестов нет.
- P-33 (stale test expectations) не исправлялся — продукт не изменяется в рамках аудита; P-21 (snapshot mismatch) сохраняется; P-26..P-28/P-32 — новые ограничения/риски v1.0.1.
- Классификация текущего bundle не импортирована (в bundle отсутствует); historical v3 классификация (14 915/4 240 needs_review) сохранена отдельно.
- Публичная редакция исключает внутренние/legacy-материалы, сырые дампы/метаданные, локальные пути/инфраструктуру (`stage-01/EXCLUDED_MATERIALS.md`).
- Итоговое решение Stage 01: **CONDITIONAL GO** (`stage-01/GO-NO-GO.md`); Stage 02 ожидает отдельного запуска с учётом условий.
