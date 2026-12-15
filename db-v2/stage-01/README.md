# Stage 01 — AS-IS Architecture Audit (финальная редакция)

**Итог:** аудит актуализирован для публичной Андромеды `70d780f` / `v1.0.1` (17 миграций, head `d1f4c7a92b60`) и прошёл внутренний quality gate с ограничениями. Production-БД, бэкапы, Directus runtime, Playwright e2e и оставшиеся внешние проверки не выполнялись; они явно перечислены как BLOCKED/ограничения. Stage 02 не начат; рабочий продукт не изменялся.

## 1. Что проверено

- **Актуальная публичная Андромеда:** `artemnoor/andromeda`, `main` `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`, тег `v1.0.1` (2026-12-12); 17 миграций, head `d1f4c7a92b60`; 83 public-таблицы, 733 колонки, 582 ограничения, 340 индексов, 19 триггеров, 9 custom-функций, 4 app-роли, 57+57 проекций.
- **PostgreSQL 16.12 (локальный изолированный кластер):** схема с нуля, 17 миграций, `alembic`/ORM-сверка, `bundle validate/dry-run/commit`, повторный импорт/идемпотентность, права ролей, 39 SQL-диагностик, 6 classification-repair integration, 3 prof-test integration.
- **Дельта-аудит `1183cfc` → `70d780f`:** 16/16 миграций неизменны; добавлена `d1f4c7a92b60_add_prof_test_saved_results` (таблица `prof_test_saved_results` + 2 SECURITY DEFINER функции), POST `/api/v1/prof-test/results` и `/resolve`, сервисы `site-editor`/`sqladmin`, изменения publication/classification/ingestion/frontend/документации. Данные bundle `1183cfc` и `70d780f` **идентичны по содержанию после CRLF→LF** (22 024 записи/551 artifact), но digest изменился `1b44c9ec…`→`296d966d…`; `validation_report.json` устарел (21 918/498, P-30). Подробно: [current-version-delta.md](current-version-delta.md).
- **Исторический снимок `1183cfc`** (16 миграций, head `a419d3e81b7c`) сохранён в `historical/snapshot-1183cfc/`; исторические SQL-результаты v3 (`de41afbb52c8`) — в `data-quality/`.
- **Исследование-основание:** `artemnoor/andromeda-db-research` `main` `7b8a6a3481c65674d7944c58c981c9bf53bad5ea`: 21 класс, 48 гипотез, 87 сценариев. Финальные статусы гипотез — **25 подтверждено / 13 опровергнуто / 10 открыто** (`stage-07/current.csv`); статусы 19/7/22 — первая серия (`experiments.csv`). Сценарии: 55/29/2/1 по исследованию; сопоставление текущей системы — **аналитическое**, не PASS приёмочных испытаний.

## 2. Ключевые количественные результаты

| Область | Значение |
| --- | --- |
| Схема `d1f4c7a92b60` | 4 схемы; 83 таблицы; 733 колонки; 582 ограничения (83 PK, 192 FK, 185 UNIQUE, 121 CHECK, 1 EXCLUDE); 340 индексов; 19 триггеров; 9 функций; 4 роли; 17 миграций; 57+57 проекций |
| Сущности / связи | 35 логических сущностей (`entities.csv`); 215 связей: 192 явных FK + 23 неявных/логических (`relationships.csv`) |
| Проблемы (публичный реестр) | **29**: 0 P0, 6 P1, 19 P2, 4 P3; классификации: 13 ARCHITECTURAL_LIMITATION, 6 CONFIRMED_RISK, 4 CONFIRMED_DATA_QUALITY_ISSUE, 4 CONFIRMED_DEFECT, 1 AUDIT_LIMITATION, 1 DOMAIN_PROPERTY. 4 внутренние/локальные проблемы (P-02, P-12, P-23, P-24) исключены из публичной редакции (см. `EXCLUDED_MATERIALS.md`) |
| Bundle `v1.0.1` | validate: 0 errors, 1 warning, 22 024 records, 551 source artifacts, 560 manual_review; digest `296d966d…`; import commit на PG16 `reconciled=true` |
| Snapshot профтеста `v1.0.1` | 152 программы, 130 выбранных планов, 22 unavailable, 14 916 строк, 9 330 classified, 13 080 assigned, 3 750 review; release_key `8431e244…` не совпадает с bundle `296d966d…` (P-21) |
| Данные текущего импорта PG16 | 53 направления, 152 программы, 77 кафедр, 127 предложений (106 exact/21 unresolved), 940 пулов, 2571 связь, 14 165 строк планов; admission_statistics 318 (score NULL 93/318 = 29,25%), historical 889 (minimum NULL 136/889 = 15,30%) |
| Provenance | evidence bridge: curriculum 14 165/14 165, pools 836/940 (104 без bridge); source_evidence 19 266 (locator/claim заполнены 100%, quoted_fragment NULL во всех, observed_at NULL 154); 551 artifact: 523 omitted_by_user_request + 24 privacy + 4 not_captured, 0 saved |
| Тесты `v1.0.1` | Backend PG16: 299 собрано; полный прогон 279 passed/18 skipped/2 failed (P-33 stale counts + один сбой диска (OSError)); повтор упавшего по диску PASS; 9 skipped выполнены отдельно (6 repair + 3 prof-test) PASS → 289 passed, 1 известный дефект P-33, 9 skipped BLOCKED. Frontend: React 199 passed/24 files; legacy 23 passed |
| Количественные утверждения | 75 утверждений в `quantitative-claims.csv`; 69 VERIFIED, 5 CORRECTED, 1 VERIFIED_FILE_CONTENT; исправлены P-22 (86/311 NULL = 27,65%, а не 225), P-01 (57/67), P-21 (8431e244 vs 296d966d), provenance bundle |

## 3. Ключевые проблемы (полный реестр — `problem-register.csv`)

- **P1 (6):** P-01 (57 из 67 release_id таблиц без guard-триггера; runtime не имеет DML канонических таблиц), P-04 (риск двойного учёта мест у внешних потребителей API; текущий UI не воспроизводит), P-07 (21/127 unresolved offerings, 560 open review), P-21 (snapshot профтеста не соответствует checked-in bundle; `/discover` fail-closed), P-22 (пробелы приёмных данных/покрытия; числа исправлены), P-33 (интеграционный тест ожидает старые счётчики 311/783/498/19 153/23 020 против 318/889/551/19 266/23 186).
- **Новые проблемы v1.0.1:** P-26 (нет retention/удаления/отзыва токена), P-27 (release_key/payload ссылки без FK/валидации), P-28 (POST prof-test без rate limit/квоты), P-29 (документация заявляет GET-only при наличии 2 POST и не описывает d1f4c7a92b60/сервисы), P-30 (validation_report 21 918/498 против validate 22 024/551), P-31 (публичный site-editor без `defaults.json`), P-32 (БД доверяет payload_sha256 вызывающего), P-33 (stale тест-ожидания).
- **Переклассифицировано:** P-03 → AUDIT_LIMITATION/P3; P-06 → DOMAIN_PROPERTY/P3 (дубли кодов — свойство домена, не дефект); P-05 → CONFIRMED_DATA_QUALITY_ISSUE/P2; P-08 → CONFIRMED_RISK/P2; P-09/P-10/P-11/P-13/P-14/P-15/P-16/P-17/P-18/P-19 → ARCHITECTURAL_LIMITATION/P2; P-20 → closed_verified/P3 (PG16.12); P-25 → CONFIRMED_RISK/P2. История: [problem-status-delta.csv](problem-status-delta.csv), [defects-and-fixes.csv](defects-and-fixes.csv).
- **P0 отсутствуют:** ни одна проблема не имеет доказанного сценария немедленной потери/компрометации production при штатном контуре; для P1 дано обоснование в `criticality_rationale`.

## 4. Артефакты

- Состояние/решения/вопросы: [PROJECT_STATE.md](../PROJECT_STATE.md), [DECISIONS.md](../DECISIONS.md), [OPEN_QUESTIONS.md](../OPEN_QUESTIONS.md), [AGENTS.md](../AGENTS.md).
- Сверка/исключения/воспроизведение: [PROVENANCE.md](PROVENANCE.md), [current-version-delta.md](current-version-delta.md), [EXCLUDED_MATERIALS.md](EXCLUDED_MATERIALS.md), [REPRODUCE.md](REPRODUCE.md), [coverage.md](coverage.md), [acceptance.md](acceptance.md), [PROGRESS.md](PROGRESS.md).
- Инвентаризация/модель: `schema-inventory.csv`, `schema-columns.csv`, `schema-tables.csv`, `migrations.csv`, `entities.csv`, `relationships.csv`, `as-is-erd.mmd`, `implicit-relationships.mmd`, `data-flows.md`, `business-rules.md`, `dependency-map.md`.
- Проблемы/сопоставление/проверки: `problem-register.csv`, `problem-status-delta.csv`, `research-mapping.csv`, `hypotheses-mapping.csv`, `quantitative-claims.csv`, `evidence-coverage.csv`, `defects-and-fixes.csv`.
- Диагностика: `current-diagnostics/` (39 SQL, `methodology-review.md`, 15 контрольных тестов, reproductions), исторические `data-quality/` v3.
- Тесты/подтверждения: `current-test-results/` (README с матрицей 18 skipped, журналы PG16/pytest/Vitest/bundle/snapshot, cluster-script tests), `evidence/` (schema counts/diff, source-locators, checksums, verification/preflight, cluster logs/harness), `verifier-negative-tests/`.
- Итоговые решения: [FINAL_REVIEW.md](FINAL_REVIEW.md), [GO-NO-GO.md](GO-NO-GO.md).

## 5. Ограничения

- Production-БД, production release key/digest, backup/restore, RPO/RTO не проверялись; parity неизвестна (P-03, Q-001).
- Directus runtime/HTTP smoke, Playwright e2e, live DAM/PDF/classification snapshot и profile job — **BLOCKED** (9 skipped); `site-editor`/`sqladmin` не запускались (нет credentials/`defaults.json`), тестов для них в публичном repo нет.
- Классификация текущего bundle не импортирована (в bundle отсутствует); DQ65/DQ66 текущего импорта пусты; historical v3 классификация (14 915/4 240 needs_review) сохранена отдельно.
- P-33 не исправлялся: продукт в рамках аудита не изменяется; полный прогон 299 тестов не зелёный.
- Публичная редакция исключает внутренние/legacy-материалы, сырые дампы/метаданные, локальные пути и инфраструктуру (см. `EXCLUDED_MATERIALS.md`).
- Stage 02 не начат.
