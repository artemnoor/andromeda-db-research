# Андромеда DB 2.0 — PROJECT STATE

> Обновляется по мере выполнения этапов. Перед продолжением после сжатия контекста читать вместе с `DECISIONS.md`, `OPEN_QUESTIONS.md`, `stage-01/PROGRESS.md`, `stage-02/PROGRESS.md` и `stage-03/PROGRESS.md`.

## Текущий этап

**Stage 03 — логическая архитектура данных: завершён (2026-12-15), CONDITIONAL GO (95,10/100); Stage 04 не начат.** Stage 01 завершён ранее в доступном безопасном объёме для публичной Андромеды `70d780f` / `v1.0.1` (17 миграций, head `d1f4c7a92b60`); исторический снимок `1183cfc` сохранён в `stage-01/historical/snapshot-1183cfc/`. Stage 02 опубликован в ветке `db-v2/stage-02-domain-model` от `d657348`; Stage 03 опубликован в ветке `db-v2/stage-03-logical-architecture` от Stage 02 `57d023dcbe33d27999d93624cdde00a0b5060d3e`. `main` и `stage-01…stage-11` не изменяются; deployment не запускается; продукт не изменялся. Перед началом Stage 03 выполнен quality gate Stage 02: свежий pytest 334 passed/0 failed/0 skipped (исторический `stage-02/raw-results/pytest.txt` с 311 не изменялся); checksums 0 errors; validate_model 0 issues.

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

## Stage 02 / 02.1 — концептуальная предметная модель (2026-12-15)

- **Ветка:** `db-v2/stage-02-domain-model`; база — `db-v2/stage-01-audit` `d657348e07eefe6c0432b76430ee47afd743df93`; продукт `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, head `d1f4c7a92b60`). Исходный Stage 02 `81cad56`; Stage 02.1 — отдельный коммит `2590258` поверх него (внешнее ревью 80,3/100 NO-GO → исправления); точечная коррекция — отдельный коммит поверх `2590258` (D-38…D-40: покрытие запрошенных целей, обязательный `query_kind`, полный контекст).
- **Пакет:** `db-v2/stage-02/` — `README.md`, `semantic-contract.md`, `domain-model.json` (версия `2.0.1-stage02.1`), `domain-model.schema.json`, `entities.csv`, `attributes.csv`, `relationships.csv`, `business-invariants.csv`, `invariant-coverage.csv`, `entity-justification.csv`, `test-coverage.csv`, `counterexamples.csv`, `admission-model.md` (02.1), `temporal-semantics.md`, `identity-model.md`, `t45-limited-validation.md`, `independent-review-response.md`, `model-complexity-review.md`, трассировки, ADR (12, включая ADR-011/012), tests/fixtures/raw-results.
- **Масштаб:** 14 доменов; 96 сущностей/понятий; **671 атрибут**; 190 связей; 50 инвариантов (32 executable + 18 conceptual/partial); 66 требований; 54 жизненных цикла; **31 свидетельство**; **29 контрпримеров**; **D-01…D-40**.
- **Проверка:** модель/схема — 0 issues; pytest — **334 passed / 0 failed / 0 skipped** с `ANDROMEDA_PRODUCT_ROOT` и `ANDROMEDA_UNIVERSITY_DOCS` (без них real/source тесты skip, не PASS); **mutation testing 20/20 killed (M01–M20)**; независимый конечный множественный оракул; AP-26…AP-29 (33 случая/57 запросов); `union_completeness`/`coverage_completeness` разделены; `query_kind` без default; `exact` только при полном известном контексте (campaign_ref/as_of), полном объединении и полном покрытии целей.
- **Реальный МГТУ:** все 940 пулов/2571 связей конвертированы в `ADM-008`; 890 per-pool exact (32 нулевых), 50 indeterminate; 127 offerings / all-pools — indeterminate (нет доказанных отношений); 7356 — сумма индивидуальных вместимостей, **не доказанная общая вместимость приёма**; 10758 невалидно.
- **ИТМО/УрФУ:** расширены реальными официальными материалами (ИТМО AI360: 180 конкурсных мест, экзамены, очная/4 года/ru, официальная таблица плана 8 семестров; УрФУ: официальный PDF плана 06.03.01 №9285 v1, 11104 ч, нагрузка/блоки); source-check по sha256/строкам при наличии локальных документов; ограничения (кредиты/формы/стоимость/все строки) сохранены.
- **T45:** выполнена только ограниченная авторская проверка ТГУ (EV-031), не слепая; **T45 остаётся OPEN**. Реальное совместное соглашение не найдено (синтетический тест сохранён, не выдаётся за реальный).
- **Трассировка:** 29/29 публичных проблем Stage 01; 87/87 сценариев (55/29/2/1); 48/48 гипотез (25/13/10); 66/66 требований; 57 AS-IS→TO-BE (`REL-...` заменено на конкретные объекты).
- **Ограничения:** taxonomy 16/22 открыта; 18 инвариантов conceptual/partial; полные планы/стоимость/места ИТМО/УрФУ не закрыты; production/БД/бэкапы/Directus/Playwright не проверялись; P-04/P-21/P-26/P-27/P-32 закрываются на реализации. **T45, таксономии 16/22 и неполное покрытие университетов не объявляются закрытыми — они перенесены в требования последующих этапов** (`GO-NO-GO.md` §3, `OPEN_QUESTIONS.md`).
- **Решение:** **CONDITIONAL GO** (оценка 92,05/100); Stage 03 не начат.

## Stage 03 — логическая архитектура данных (2026-12-15)

- **Ветка:** `db-v2/stage-03-logical-architecture`; база — Stage 02 `57d023dcbe33d27999d93624cdde00a0b5060d3e`; продукт `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, head `d1f4c7a92b60`). **Решение: CONDITIONAL GO к Stage 04 (оценка 95,10/100); не production.**
- **Пакет `db-v2/stage-03/`:** 16 логических модулей; **99 логических компонентов** (45 canonical, 13 assertion, 4 relationship, 7 dictionary, 10 event, 2 observation, 5 optional, 9 derived, 3 operational, 1 deferred); **204 логических отношения** (190/190 REL Stage02 + 14 механизмов); **96/96** concepts, **671/671** атрибута, **50/50** инвариантов, **66/66** требований, **29/29** проблем, **48/48** гипотез, **87/87** сценариев; `logical-model.json`+schema, CSV, Mermaid, 13 JSON-контрактов, ADR-013…027, 30 сценариев Stage04, 24 обязательства.
- **Ключевые решения:** PostgreSQL 16.12 как каноническое хранилище; типизированное реляционное ядро + управляемые справочники/реестр типизированных расширений (без EAV/JSONB-ядра); типизированные доменные утверждения + provenance-цепочка (`accepted_fact` — квитанция ref+digest); селективная бивременность (не для всех 99); локальные неизменяемые ревизии + release manifest/digest + атомарная активация + transactional outbox; единый эталон `seat-aggregation-v2` (`query_kind` без default, полный контекст, union/coverage completeness, bounds); identity ID+scoped external ID+кандидаты+обратимые merge/split/unmerge; RBAC+RLS/views+query-time revocation; производные поисковые документы/подготовленные E5-векторы с версиями/доступом/отказом; две таксономии 16/22 сохранены раздельно (16 — продуктовая каноническая, 22 — отдельная/legacy, миграция OPEN).
- **Проверки:** Stage02 quality gate 334 passed/0 failed/0 skipped, checksum 0, validate 0; Stage03 validator 0 issues; Stage03 full pytest 44 passed; validator negative 22 passed (21 повреждение+позитив); mutation testing guard 20/20 killed; изолированный PostgreSQL 17 prototype 13/13 checks ok (первый failed attempt 11/13 сохранён; D-13/D-14); preflight/checksums — см. `raw-results/`.
- **Не выполнено/OPEN:** Stage 04 не начат; физическая реализация/миграции/продукт не изменялись; T45, S15–S19/S17, PG16 parity, production backup/RPO/RTO/Directus/Playwright, полные ИТМО/УрФУ, реальное совместное соглашение, миграция 14 915/4 240 needs_review, 18 conceptual/partial, юридические сроки/ранги источников, P-04/P-21/P-25/P-26/P-27/P-28/P-32/P-33 closure — OPEN/PARTIAL/BLOCKED (см. `stage-03/open-obligations.csv`).

## Stage 04 ожидает (открытые вопросы не закрыты)

Экспериментальная проверка логической архитектуры (`stage-03/stage04-test-plan.md` EX-01…EX-18; 30 сценариев): чистое развёртывание PG16.12, представимость/целостность/импорт/идемпотентность/история/конфликты/публикация/конкурентное редактирование S19/отзыв прав/восстановление/поиск/проекции/локальные ревизии/расширяемость/нагрузка S15–S16/стоимость S17/новый вуз T45; затем Stage 05 — физическая реализация/миграция (PostgreSQL DDL/индексы/JSONB/очереди/RLS/bitemporal/retention), production parity/backup.
