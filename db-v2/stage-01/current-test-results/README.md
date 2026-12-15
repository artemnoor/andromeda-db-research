# Результаты проверок актуальной Андромеды `70d780f` / `v1.0.1`

Окружение: локальный изолированный PostgreSQL 16.12 (loopback, порт 55433; БД `academic_data_audit_dev` для импорта/диагностики, `academic_data_test` для штатных integration-тестов, `academic_prof_test_audit_dev` для prof-test integration, `academic_controls` для SQL-контроля). Production не использовался; секреты/`.env` продукта не публикуются. Все локальные пути и имя пользователя ОС в опубликованных журналах заменены плейсхолдерами.

## 1. Bundle и PostgreSQL 16

| Проверка | Результат | Файл |
| --- | --- | --- |
| `academic-data db upgrade` на чистой БД | `d1f4c7a92b60`, 17 миграций, EXIT=0 | `pg16-db-check.txt` |
| `academic-data db check` | connected, postgres_major=16, schema_revision=d1f4c7a92b60 | `pg16-db-check.txt` |
| `bundle validate` | valid=true, 0 errors, 1 warning, 22 024 records, 551 artifacts, 560 manual_review; digest `296d966d…` | `bundle-validate-current.json` |
| `bundle import --dry-run` | database_connection_opened=false, release_key `bmstu-2026:296d966d…:bmstu-2026-bundle-v5` | `bundle-dryrun-current.json` |
| `bundle import --commit` (PG16) | committed, schema_revision `d1f4c7a92b60`, reconciled=true, 560 manual_review | `bundle-import-commit-report.json` |
| Независимый подсчёт JSONL | data/*.jsonl = 22 024; source_artifacts.jsonl = 551; `validation_report.json` = 21 918/498 (расхождение, P-30) | `bundle-counts.json` |
| Права ролей | runtime SELECT 65 public tables; DML только 4 proposal-таблицы; prof_test_saved_results недоступна; EXECUTE 2 функций только runtime | `pg16-privileges.json` |
| Профтест snapshot | release_key `8431e244…`, 152 programs, 130 selected plans, 22 unavailable, 14 916 rows, 9 330 classified, 13 080 assigned, 3 750 review; не совпадает с checked-in bundle `296d966d…` (P-21) | `prof-test-snapshot-header.json` |

## 2. Backend pytest (Python 3.14.6, pytest 8.4.2)

Полный прогон на PostgreSQL 16.12: **собрано 299 тестов; 279 passed, 18 skipped, 2 failed, 1 warning; 27:15**.

- **P-33 (дефект продукта/тестов):** `tests/integration/test_postgres_import.py::test_commit_is_idempotent_and_failed_activation_rolls_back` — FAILED: `assert 318 == 311` (ожидания теста 311/783/498/19 153/23 020 против фактического bundle 318/889/551/19 266/23 186).
- **Артефакт окружения аудита (не дефект продукта):** `tests/test_bmstu_ingestion.py::test_candidate_bundle_requires_review_and_preserves_base_facts` — FAILED с `OSError: [Errno 28] No space left on device` из-за одновременного заполнения диска при подготовке аудиторских фикстур. Изолированный повторный запуск после освобождения диска: **1 passed in 106.69s** (`pytest-rerun-candidate-bundle.log`).
- Полный журнал: `pytest-pg16.log`; предупреждение — StarletteDeprecationWarning (`httpx`/`testclient`).

### Первоначальные 18 skipped: причина и возможность выполнения

| Тест(ы) | Кол-во | Причина | Статус в refinement |
| --- | --- | --- | --- |
| `test_prof_test_results_postgres.py` (3) | 3 | Требовался `PROF_TEST_RESULTS_DATABASE_URL` | **ВЫПОЛНЕНЫ**: 3 passed на отдельной одноразовой БД PostgreSQL 16 `academic_prof_test_audit_dev` (roundtrip после restart, token digest/least privilege, collision) — `pytest-prof-test-postgres.log` |
| `test_classification_repair_postgres.py` (6) | 6 | Требовались `ANDROMEDA_REPAIR_IT=1` и `ANDROMEDA_REPAIR_IT_DATABASE_URL` | **ВЫПОЛНЕНЫ**: 6 passed на PostgreSQL 16 (dry-run, apply, idempotency, append-only guards, rollback, drift rejection) — `pytest-classification-repair-postgres.log` |
| `test_api_read_profile.py` (1) | 1 | Требовался `ANDROMEDA_PROFILE_OUTPUT` и seeded isolated profile job | BLOCKED в полном прогоне; может быть запущен при явном env output и заполненной БД (в аудите не запускался) |
| `test_directus_runtime.py` (1) | 1 | Нужны `DIRECTUS_TEST_URL` и локальные admin credentials/Directus runtime | BLOCKED: Directus runtime не развёрнут (Docker/сервис не проверялись) |
| `test_bmstu_plan_capture_and_scope.py` (5) | 5 | Отсутствует fixture `090303-01-current-official.pdf` в публичном repo | BLOCKED: исходный PDF не входит в публичный repo; live-запрос запрещён |
| `test_bmstu_plan_capture_and_scope.py::...live_dam...` (1) | 1 | Нужны `ANDROMEDA_LIVE_DAM=1` и `ANDROMEDA_PUBLIC_DAM_ID` | BLOCKED: live-источник не опрашивался |
| `test_classification_repair.py::test_live_snapshot...` (1) | 1 | Нужен `ANDROMEDA_CLASSIFICATION_SNAPSHOT` (read-only public snapshot отсутствует) | BLOCKED: snapshot не входит в публичный repo |
| **Итого** | **18** | | **9 выполнены в refinement; 9 остаются BLOCKED с причинами** |

### Архитектурные гарантии, проверенные тестами

- Границы импортов (`test_import_boundaries.py`): domain/contracts/ingestion/release-bundles не импортируют API/DB/FastAPI/SQLAlchemy; ingestion не зависит от DB; release-bundles независим.
- Публикация/идемпотентность/rollback/конкурентность: интеграционные тесты `test_postgres_import.py` проходят, кроме устаревшей проверки счётчиков P-33; проверены CAS/блокировки/атомарность rollback, сохранение прежних релизов, идемпотентность, отказ невалидной активации, права Directus.
- Proposal workflow/модерация: lifecycle, revisions/evidence/events append-only, CAS, отказ без политики, конкурентные решения, публикация в одной транзакции.
- Classification repair: 6 PostgreSQL-тестов прошли; unit-тесты repair прошли.
- Prof-test saved results: 3 PostgreSQL-теста прошли; contract/unit-тесты прошли в общем прогоне.
- Новые сервисы `site-editor`/`sqladmin`: **автоматических тестов в публичном repo не найдено** (проверено поиском); не запускались (нет внешних credentials/systemd и `defaults.json` для site-editor — P-31). Это ограничение покрытия.

## 3. Frontend

| Проверка | Результат | Файл |
| --- | --- | --- |
| React Vitest (`frontend`, v1.0.1) | **199 passed / 24 files, EXIT=0** | `vitest-current.log` |
| Legacy Node test (`frontend/legacy`) | **23 passed, EXIT=0** | `legacy-test-current.log` |
| Playwright e2e / визуальный прогон | не запускались (нужен полный стек/браузеры/время); BLOCKED | — |

## 4. Итоговая оценка тестирования

- Пройдено/перепроверено: 279 (полный прогон) + 1 повтор упавшего по окружению + 9 ранее skipped = **289 успешных тестов**; 1 подтверждённый дефект теста/данных (P-33) остаётся; 9 skipped заблокированы внешними условиями (Directus/live PDF/снимок классификации/profile job).
- Не заявляется: production-приёмка, Directus runtime, Playwright e2e, полный зелёный прогон 299 тестов (P-33 не исправлялся — продукт не изменяется в рамках аудита).
