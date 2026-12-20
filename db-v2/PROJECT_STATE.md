# Андромеда DB 2.0 — PROJECT STATE

> **Актуализация Stage 03.1 (2026-12-16):** критические дефекты A–F внешнего ревью логической архитектуры воспроизведены, исправлены и перепроверены на изолированном PostgreSQL 16.12 (18/18 checks; server_version=16.12). Логическая модель: **16 модулей / 101 компонент / 207 отношений / 1202 строки атрибутов** (Stage 02 96/671/190/50/66 не изменялся). Проверки: validator 0 issues; full pytest **167 passed**; validator negative **41 passed** (22 старых + 19 новых); mutation **35/35 killed** (20 старых + 15 новых M21–M35); Stage 02 fresh **334 passed / 0 failed / 0 skipped**; preflight/checksums 0. Новые артефакты: `independent-review-response.md`, `counterexamples.csv`, `defects-and-fixes.csv` (D-01…D-23), `completeness-contract.md`, `concurrency-contract.md`, `canonical-ownership-review.csv`, `architecture-complexity-review.md`, `invariant-test-coverage.csv`, `mutation-classification.csv`, ADR-028…033; контракты 8 обновлены до 1.1.0; Stage 04 plan расширен EX-19…EX-28 + warm-up/окна/повторы/S17 protocol, 42 сценария; 24 обязательства пересмотрены. Оценка Stage 03.1: **96,20/100, CONDITIONAL GO к Stage 04, не production**. Открытые ограничения: T45/S15-S19/S17 нагрузка и реальные тарифы, полные ИТМО/УрФУ, реальное соглашение, taxonomy migration, 18 conceptual/partial, production clean-deploy parity/backup/RPO/RTO, Directus/Playwright/legal retention, owner/DBA bypass и residual network window. Production/backend/UI/Stage04/Stage05 не изменялись; локальные пути/секреты не публикуются.


> Обновляется по мере выполнения этапов. Перед продолжением после сжатия контекста читать вместе с `DECISIONS.md`, `OPEN_QUESTIONS.md`, `stage-01/PROGRESS.md`, `stage-02/PROGRESS.md` и `stage-03/PROGRESS.md`.

## Текущий этап

**Stage 05.1.1 — remediation после независимого аудита (2026-12-17).** Независимый аудит `8b179039ef55f6ce20a91ba5f6bb8393d03c1093` подтвердил 19 дефектов (F-01…F-19) в Stage 05.1. Remediation выполнена в product `db-v2/physical-implementation`, коммит `91ea1b6bb0a4df5ab4060fc0755f631302c85037` (новая forward-only `0006_remediation`; `0001…0005` неизменны): foreign-компоненты и полный scope публикации, full/bounded coverage + temporal/duplicate-version/completeness, канонические владельцы/права/решения, grant/revoke boundaries, receipt integrity и checked read API, конкурентность/идемпотентность/отзыв, unmerge `effective_at`, deterministic UUID и воспроизводимый `manifest_digest` (`64649932adf3960ca9fce137d9bdbef3fff1417da90767047a9f7674cc243fb0`), реальный импорт с 1459 claims/evidence/receipts, provenance `organization_id` + backfill-report, ORM/DDL parity contract, индексы и benchmark 10479 entries. Fresh clone: **43 passed / 0 failed / 0 skipped** на PostgreSQL 16.12 (377.85 s); upgrade 0005→0006 с данными PASS; исторический audit suite 1 passed / 16 failed ожидаемо (старые тесты фиксировали дефекты). Пакет: `stage-05/05-01-academic-core/remediation/` (`README.md`, `PLANS.md`, `PROGRESS.md`, `TASK_STATE.md`, `remediation-matrix.csv` 26 строк, `regression-results.md`, `physical-schema-changes.md`, `import-verification.md`, `remaining-limitations.md`, `GO-NO-GO.md`, `REPRODUCE.md`, `raw-results/`, `evidence/`). Решение: **NO self-GO** — результат передан на независимую re-audition; production NO-GO, Stage 05.2/05.3 не начинались. Ограничения/блокеры: KL-01 commit visibility, KL-02 owner/DBA/сеть, KL-03 T45/taxonomy-22/21 quarantine, BLOCKED-01 production parity/PITR/RPO/RTO, BLOCKED-02 слепая проверка/реальное соглашение. [Пакет remediation](stage-05/05-01-academic-core/remediation/README.md) · [Решение](stage-05/05-01-academic-core/remediation/GO-NO-GO.md).

**Stage 05.1 — физическая реализация академического ядра (2026-12-17, историческая самооценка до аудита).** В изолированном контуре `backend/db_v2` (product-ветка `db-v2/physical-implementation`, от `70d780f`) реализованы 5 forward-only миграций (`0001_foundation`…`0005_publication`), 8 прикладных схем, **79 таблиц + 1 view**, 153 функции (93 SECURITY DEFINER, 0 PUBLIC EXECUTE), 79/79 RLS default-deny, 0 табличных грантов прикладным ролям; владелец — `andromeda_db2_owner`. Реальный импорт публичного академического среза МГТУ (commit `70d780f`, pinned SHA-256 7 файлов): 410 source rows → 389 canonical, 412 observations, 21 quarantined (`missing_program_reference`), 390 external IDs, 2 таксономии 16/22 (38 категорий), round-trip 1096/0 ошибок. Опубликованы v1 (1479 entries, `manifest_digest=98f782942209a68457722121b4aa367ab518fe7b887be1aa32c5340f26c8894e`, `verify_release.valid=true`) и v2 с контролируемыми изменениями (переименование программы, версия подразделения, форма реализации), проверены конкурентная активация, rollback, retract, историческое чтение, неизменяемость, повреждение манифеста/версии и `pg_dump`/`pg_restore`. Полный pytest на PostgreSQL 16.12: **25 passed / 0 failed / 0 skipped** (117.72 s). Решение: **CONDITIONAL GO** для изолированного контура, **NO-GO** для production и Stage 05.2/05.3. Артефакты: `stage-05/05-01-academic-core/` (`GO-NO-GO.md`, `physical-model.md`, `physical-erd.mmd`, `import-report.md`, `release-verification.md`, `test-results.md`, `defects-and-fixes.csv`, `remaining-limitations.md`, `REPRODUCE.md`, ADR-001…007, CSV/raw-results/evidence). Ограничения: commit visibility window (`recorded_at` ≠ commit), T45/S15–S19/S17 OPEN, taxonomy-22 historical migration (14 915/4 240 needs_review) не выполнялась, реальное совместное соглашение не проверялось, owner/DBA bypass, остаточное сетевое окно после `emit_gate`, production parity/PITR/RPO/RTO не проверялись, ADM/CUR/CAR отложены. Production/DB 1.0/backend/frontend не затрагивались; секреты/приватные дампы не публиковались. [Решение](stage-05/05-01-academic-core/GO-NO-GO.md) · [Отчёт](stage-05/05-01-academic-core/README.md).

**Stage 04.3 (2026-12-16).** PostgreSQL 16.12 выпустил 63 типизированных компонента 19 семейств МГТУ. Проверены связность, 328 строк планов, две таксономии, отказ и отзыв, история и PITR. A — CONDITIONAL GO для проверенных изолированных частей 05.1–05.7 после решения владельца. B, C и D — NO-GO. [Дорожная карта](stage-04/implementation-roadmap.md) · [Итог](stage-04/FINAL_REVIEW.md).

**Stage 04.2 · итог (2026-12-16).** PostgreSQL 16.12 прошёл испытания типизированного выпуска МГТУ, предметных правил, сохранённых результатов, HTTP, конкурентной активации и PITR. Для полного обязательного ядра и отдельных уровней миграции, эксплуатации и production установлены четыре решения NO-GO. [Допуск](stage-04/GO-NO-GO.md) · [Доказательства](stage-04/FINAL_REVIEW.md).

**Stage 04.2 · M1 (2026-12-16).** Выпущен проверенный узкий срез МГТУ из пяти типизированных фактов с канонической квитанцией, версией политики и воспроизводимым чтением. [Сквозной прогон](stage-04/raw-results/integrated042.json).

**Stage 04.1 · итог (2026-12-16), NO-GO к Stage 05.** Четыре исходных FAIL устранены на проверенных маршрутах экспериментального runtime и остаются PARTIAL по полным критериям. Два длинных окна 30/100 вузов, защищённый PITR, пересборка проекции и локальный E5 зафиксированы. 56 из 101 компонентов частично представлены, 45 остаются заблокированными. [Решение](stage-04/GO-NO-GO.md) · [Итоговое ревью](stage-04/FINAL_REVIEW.md).

**Stage 04.1 · M2–M4 (2026-12-16).** Сквозные runtime-роли проверены в независимом PostgreSQL с отзывом, выпусками, outbox и выдачей. Архив МГТУ восстановлен полностью на уровне источника, типизированный срез расширен. Основания и остатки в [прогрессе](stage-04/PROGRESS.md).

**Stage 04.1 · M1 (2026-12-16).** Добавлен прикладной SQL runtime с пятью раздельными ролями. Синтетическая регрессия четырёх исходных FAIL выполнена; решение Stage 04 сохраняется до проверки открытых сквозных условий. [Текущий прогресс](stage-04/PROGRESS.md).

**Stage 04 — экспериментальная проверка, решение NO-GO к Stage 05 по текущим доказательствам (2026-12-16).** В отдельном PostgreSQL 16.12 воспроизведены и классифицированы дефекты полноты и количества мест, канонической квитанции и политики манифеста. Изолированно проверены scope/digest/union, идемпотентность, CAS, RLS/emit gate, backup и WAL/PITR, полный входной корпус МГТУ и типизированный срез. Stage 03.1 167 тестов и 18 smoke выполнены заново; Stage 02 333 теста прошли и один остановился на несовпадении SHA текущего экспорта ИТМО. См. [прогресс](stage-04/PROGRESS.md) и [решение](stage-04/GO-NO-GO.md).

**Stage 03 — логическая архитектура данных: завершён (2026-12-15), CONDITIONAL GO к Stage 04 (96,20/100; Stage 03.1).** Stage 01 завершён ранее в доступном безопасном объёме для публичной Андромеды `70d780f` / `v1.0.1` (17 миграций, head `d1f4c7a92b60`); исторический снимок `1183cfc` сохранён в `stage-01/historical/snapshot-1183cfc/`. Stage 02 опубликован в ветке `db-v2/stage-02-domain-model` от `d657348`; Stage 03 опубликован в ветке `db-v2/stage-03-logical-architecture` от Stage 02 `57d023dcbe33d27999d93624cdde00a0b5060d3e`. `main` и `stage-01…stage-11` не изменяются; deployment не запускается; продукт не изменялся. Перед началом Stage 03 выполнен quality gate Stage 02: свежий pytest 334 passed/0 failed/0 skipped (исторический `stage-02/raw-results/pytest.txt` с 311 не изменялся); checksums 0 errors; validate_model 0 issues.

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


## Stage 03.1 — устранение дефектов A–F (2026-12-16)

- **Ветка/база:** `db-v2/stage-03-logical-architecture`; база Stage 02 `57d023dcbe33d27999d93624cdde00a0b5060d3e`; продукт `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, head `d1f4c7a92b60`). Подготовлен отдельный коммит поверх `6691f13`; Stage 01/02/исследование/продукт не изменялись.
- **A — темпоральность:** unknown boundary/period ≠ infinity; explicit open только флагом; half-open/empty/invalid; status_history/retraction/supersedes/partial correction/future change; canonical value equality; timezone; unified с Stage 02 `temporal_identity.py`. `tests/test_temporal_semantics.py` 14 тестов; M21/M22; PG16 T02/T06.
- **B — accepted_fact receipt:** `prv.accepted_fact` хранит canonical_target_ref/canonical_version_ref/predicate/value_digest/value_type/schema_version/canonicalization_version; `accepted_value` — вход операции/производное чтение из canonical_version_ref, НЕ независимая колонка; canonical serialization/digest verification/derived view. `tests/test_fact_receipt.py` 10 сценариев; M23/M24; PG16 T02.
- **C — completeness proof / seat-aggregation-v3:** новый минимальный компонент `prv.completeness_proof` (7 статусов; scope/source/edition/corpus/checksum/method/exclusions/review/decision/confirmed_at/invalidation); v3 exact требует complete/fresh/reviewed/matching proof; `seat-aggregation-v2` и Stage 02 AP-01…AP-29 сохранены. `tests/test_completeness.py` 14+ кейсов/16 тестов; M25–M27; PG16 T06/T18; `completeness-contract.md`, ADR-028.
- **D1–D4 — публикация:** immutable content `pub.release` (FSM draft→validated→archived/retracted; active derived), append-only `pub.release_validation` bound to manifest_digest, `pub.release_activation` (validation_ref+manifest_digest, one active per channel/scope); OLD+NEW manifest/release guards, DELETE forbidden, required components/closure/digest; advisory lock + outbox same transaction. `tests/test_publication_lifecycle.py`; M28/M29; PG16 T05/T14/T17; `publication-protocol.md`, `concurrency-contract.md`, ADR-030.
- **E/F — доступ/отзыв:** fail-closed scope descriptors (explicit/unrestricted/not_applicable/unknown/omitted), mandatory valid_period against server now, server_session identity/roles/auth_version; row filter fail-closed; revoke exclusive epoch lock bumps epoch/authorization_version; emit gate in fresh READ COMMITTED under shared epoch lock rejects repeatable-read snapshot/stale epoch/revoked grant; residual network window documented. `tests/test_access_revocation.py` 14-сценарная матрица + concurrency; M30–M33; PG16 T08/T17; `access-control.md`, `concurrency-contract.md`, ADR-031.
- **Идемпотентность/outbox:** локальная атомарная модель effect+result+idempotency row (insert-on-conflict unique, rollback снимает резервирование); длинные операции state machine received/in_progress/completed/failed_retryable/failed_terminal/conflict; outbox effect+processed_event atomic, processed без effect запрещён. `tests/test_idempotency_outbox.py` 11 сценариев; M12/M34; PG16 T12/T13/T16; ADR-033.
- **Идентичность/внешние ID/расширения:** merge/split/unmerge сериализуются advisory lock/каноническим lock order/SERIALIZABLE+retry с проверкой цикла после lock; scoped external ID overlap классифицируется (new/idempotent_duplicate/disjoint/reuse/review/conflict/editorial decision), а не одним UNIQUE; extension definition/value проверяют owner_scope/applies_to/cardinality/unit/version/archive/core_conflict/duplicate/core limits без EAV. `tests/test_identity_concurrency.py`, `tests/test_extensions.py`; M35/M15/M16; PG16 T01/T04/T15/T07; ADR-032.
- **Проверки/артефакты:** validator 0 issues; `raw-results/logical-model-validation.json`; full pytest **167 passed**; negative **41 passed**; mutation **35/35 killed**; PG16.12 isolated prototype **18/18 checks** (`postgres_version=16.12`, `is_pg16_12=true`; historical PG17 и failed attempts сохранены; собственный временный кластер, чужие/production не трогались); Stage 02 fresh 334 passed/0 failed/0 skipped; checksums 0; preflight 0. `canonical-ownership-review.csv` 101, `invariant-test-coverage.csv` 50, `mutation-classification.csv` 35, `counterexamples.csv` A–I, `defects-and-fixes.csv` D-01…D-23, ADR-028…033; 8 контрактов обновлены до 1.1.0; 42 Stage04-сценария, EX-01…EX-28, 24 обязательства пересмотрены (OB-23: PG16.12 prototype 18/18 выполнен, final clean deploy/load остаётся).
- **Решение:** **CONDITIONAL GO к Stage 04 (96,20/100), не GO на production**; production/backend/UI/миграции/Stage04/Stage05 не выполнялись. Открытые ограничения не скрыты (см. `stage-03/open-obligations.csv`, `OPEN_QUESTIONS.md`).

## Stage 05.1 — физическая реализация академического ядра (2026-12-17)

- **Ветки/базы:** research `db-v2/stage-05-physical-implementation` (от `49935b7`), product `db-v2/physical-implementation` (от `70d780f`); код в `backend/db_v2` — изолированный контур. Production, DB 1.0, существующие backend/frontend и миграции не изменялись; Stage 05.2 не начинался.
- **Реализация:** `0001_foundation` (gov/ing/idn/prv, роли/сессии/epoch/emit gate, temporal/provenance/idempotency), `0002_org_core` (организации/подразделения/кампусы/типизированные отношения/соглашения/циклы), `0003_academic` (таксономии 16/22, стандарты, направления/программы/профили/реализации, joint), `0004_identity_provenance` (внешние ID, match/merge/split/unmerge/rename/recode/redirects, `prv.version_catalog`, `accepted_fact` receipt), `0005_publication` (политика `academic-core-05.1` v1, манифест, валидация, атомарная активация/rollback/retract, чтения, outbox). Итого 79 таблиц + 1 view, 153 функции (93 SECURITY DEFINER), 79/79 RLS default-deny, 0 табличных грантов и 0 PUBLIC EXECUTE прикладных ролей; владелец `andromeda_db2_owner`.
- **Импорт и выпуски:** реальный публичный срез МГТУ (`70d780f`, 7 pinned SHA-256): 410 source rows → 389 canonical, 412 observations, 21 quarantine (`missing_program_reference`), 390 external IDs, 77 подразделений, 53 направления, 152 программы/профиля, 106 реализаций, 226 орготношений, 2 таксономии/38 категорий, round-trip 1096/0 ошибок; v1 1479 entries (`manifest_digest=98f78294…`), v2 с контролируемыми изменениями. Проверены конкурентная активация, rollback/retract, историческое чтение, неизменяемость, повреждение манифеста/версии, `pg_dump`/`pg_restore`.
- **Испытания:** PostgreSQL 16.12 (`server_version_num=160012`): **25 passed / 0 failed / 0 skipped** (117.72 s) по M0–M6 A–G; deploy с нуля/повтор/guard и одинаковый SHA-256 отпечаток схемы; security matrix/RLS/direct SQL/revocation/epoch/pooling/joint; backup/restore. Свидетельства: `stage-05/05-01-academic-core/raw-results/` и `evidence/`.
- **Документы:** `README.md`, `PLANS.md`, `PROGRESS.md`, `TASK_STATE.md`, `physical-model.md`, `physical-erd.mmd`, `migration-inventory.csv`, `physical-mapping.csv`, `invariant-verification.csv`, `access-matrix.csv`, `import-report.md`, `release-verification.md`, `test-results.md`, `defects-and-fixes.csv`, `remaining-limitations.md`, `GO-NO-GO.md`, `REPRODUCE.md`, `ADR/` (ADR-001…007).
- **Решение:** **CONDITIONAL GO** для изолированного контура Stage 05.1; **NO-GO** для production и Stage 05.2/05.3. Открытые ограничения: commit visibility window (`recorded_at` ≠ commit), T45/S15–S19/S17 OPEN, taxonomy-22 historical migration (14 915/4 240 needs_review) не выполнялась, реальное совместное соглашение не проверялось (joint-сценарий синтетический), owner/DBA bypass, остаточное сетевое окно после `emit_gate`, production parity/PITR/RPO/RTO не проверялись, ADM/CUR/CAR отложены (см. `stage-05/05-01-academic-core/remaining-limitations.md`, `OPEN_QUESTIONS.md` Q-030).

## Stage 05.1.2 · 2026-12-18

Исходный product 91ea1b6, research 69530c7 и повторный аудит 2254934. В обеих рабочих ветках codex/stage-05-1-2 подготовлены изменения только для академического контура. Product ebcd50f включает 0007_integrity и 0008_quarantine. Сохранены 12 Git-объектов SQL и Alembic ревизий 0001–0006. Область проверки — локальный PostgreSQL 16.12. Решение о приёмке остаётся за отдельным аудитом.

Итог Stage 05.1.2. На чистом клоне ebcd50f прошли 67 продуктовых и 21 дополнительная проверка. Сверены 7 395 записей v1 и 1 459 цепей на новом импорте МГТУ. В матрице 14 PASS и 7 PARTIAL. Ожидается независимый аудит. Production и Stage 05.2/05.3 закрыты. [Пакет проверки](stage-05/05-01-academic-core/remediation-02/README.md).

## Независимая приёмка 05.1.2 · 2026-12-18

**NO-GO** для приёмки ebcd50f, 05.2, 05.3 и производства. На PostgreSQL 16.12 обычный запуск дал 66/67, с M1 в начале 67/67, дополнительные проверки 21/21. Матрица 13 PASS, 5 PARTIAL, 3 FAIL. Подтверждены конфликт смежных периодов и изменение результата завершённого импорта. [Заключение и решения по семи направлениям](stage-05/05-01-academic-core/independent-audit-02/README.md).

## Stage 05.1.3 · 2026-12-18

Product [b66b6b6](https://github.com/artemnoor/andromeda/tree/b66b6b69f4e9d73db89c6b7ddc5efdd67da537f0/backend/db_v2) от ebcd50f, research от ed6f126. В обеих копиях ветка codex/stage-05-1-3. Новые миграции 0009_contracts и 0010_snapshot, исходные 0001–0008 сохранены. Введены дата выпуска, доказательство видимого состава, неизменяемые попытки импорта и адаптеры публикации. Проверены закреплённая выборка МГТУ, синтетические Campus и 30 вузов. Изменения не затрагивают DB 1.0, production или старые аудиты. [Материалы и ограничения](stage-05/05-01-academic-core/evolution-03/README.md).

На чистом клоне прошли четыре полные серии по 84 теста и 21 дополнительная проверка. МГТУ совпал по всем прежним количествам. Самооценка 15 PASS, 6 PARTIAL, 0 FAIL. Рекомендована независимая приёмка. Переход к 05.2/05.3 и производство остаются отдельными решениями.

## Уточнение 05.1.3 · 2026-12-18

Начата доработка 05.1.3 в codex/stage-05-1-3-fixes от b66b6b6 / 960022c. Переход на 0011_hardening проверяется в отдельном контуре PostgreSQL 16.12. [Журнал](stage-05/05-01-academic-core/hardening-03/TASK_STATE.md).

[Итог доработки 0011](stage-05/05-01-academic-core/hardening-03/README.md) для [product 8000cce](https://github.com/artemnoor/andromeda/tree/8000cceb80313efd7324dd07d828f34fe60b23e0/backend/db_v2). На чистом клоне прошли четыре порядка по 96 тестов, 21 проверка из прежней приёмки, два варианта восстановления импорта и лабораторный PITR. Самооценка 18 PASS и 3 PARTIAL. Передача на независимую проверку рекомендована. Открыты AC-09, AC-10 и AC-21 в обозначенных границах.

## Независимая приёмка 05.1.3 · 2026-12-20

Работа по повторной приёмке находится в [acceptance-03](stage-05/05-01-academic-core/acceptance-03/TASK_STATE.md) на отдельных ветках `codex/stage-05-1-3-acceptance`. Отправные точки опубликованных fixes — 8000cce / 3faa5d6. Сохранены [исходные проверки](stage-05/05-01-academic-core/acceptance-03/initial/) открытых AC-09, AC-10 и AC-21.

Промежуточный результат приёмки опубликованной 0011 и итерации 0012 хранится в [журнале](stage-05/05-01-academic-core/acceptance-03/TASK_STATE.md). Штатный набор 96 × 4 прошёл на 0011, четыре дополнительных транзакционных сценария не прошли. Программа проверки расширена.

В эксперименте нового потребителя одна база содержит Academic, Campus, музей и выставки. Тест обновления и восстановления подтвердил старый и новый форматы доказательств. Подробности и границы [проверки восстановления](stage-05/05-01-academic-core/acceptance-03/restore-extension.md).

Два дополнительных расхождения при [проверке 0012](stage-05/05-01-academic-core/acceptance-03/TASK_STATE.md) касались повторов внешнего номера и точного дробного предела. Тесты воспроизводят оба случая. Продолжается сверка собранной версии из опубликованных веток.

Кандидат 884eff8 включает [повторное испытание импорта](stage-05/05-01-academic-core/acceptance-03/ac09.md), пакет разработчика и загрузку таблиц без ручной правки ядра. Из отдельно установленного пакета выполнено обновление 0005 → 0012 дважды. При росте каталога до 64 новых типов исходный выпуск сохранил воспроизводимость.

Опубликован код 118f6c1 и пакет проверок 8296fc6 на `codex/stage-05-1-3-acceptance`. Из GitHub получены новые чистые клоны, контроль связности объектов Git прошёл. В [независимом ревью](stage-05/05-01-academic-core/acceptance-03/final-review.md) зафиксированы замечания к спецификации и сопровождению.

Из чистых клонов 118f6c1 / 8296fc6 на PostgreSQL 16.12 воспроизведены установка, инвентаризация, МГТУ и прежние измерения, включая 30 вузов. Для большего объёма добавлено [дополнительное испытание](stage-05/05-01-academic-core/acceptance-03/capacity.py) по 1 478 элементов на вуз.

После [дополнительного ревью](stage-05/05-01-academic-core/acceptance-03/final-review.md) добавлена загрузка из нескольких таблиц с неизменёнными именами столбцов, связями по локальным кодам и отдельными доказательствами по строкам. На 118f6c1 пройдены все внешние сценарии, включая обновление, восстановление и сравнение связанных каналов.

После снабжения SDK картами источников и точными UUID на [5423b7a](stage-05/05-01-academic-core/acceptance-03/initial/clean-5423b7a.json) прошли четыре порядка по 186 тестов и независимый пакет. [30 полных синтетических вузов](stage-05/05-01-academic-core/acceptance-03/initial/capacity-118f6c1.json) прошли на том же SQL. Выявлена зависимость регистрации нового типа от долгого чтения старого. Идёт проверка новой миграции 0013_registry.

В рабочей 0013 выбор происхождения отложен до соединения с манифестом. Для 256 типов проверены 256 обращений к полям на один проход и одно для первого выпуска. При [повторном ревью](stage-05/05-01-academic-core/acceptance-03/final-review.md) дополнительно воспроизведены дефекты коротких имён и определения области при смене соглашения.

Подготовлены 0013_registry и [инструкция для владельца данных](https://github.com/artemnoor/andromeda/blob/08ca682b0aa921f7231a44415d4ac391b0566833/backend/db_v2/QUICKSTART.ru.md). Проверены отдельное назначение роли после обновления, сохранность подписанных записей и связанное исправление двух таблиц. Финальный пакет сверяется на новых клонах.

На чистой паре 08ca682 / 9ee240b успешно пройдены bench, large, import и fleet. Подтверждены 410 исходных строк, 389 канонических объектов, 1 479 записей и 1 459 принятых фактов. Сверены отдельные парные измерения на 1 479 и 10 479 строках. Продолжается разбор разброса времени в построчном режиме.

Сравнены [девять регрессий](stage-05/05-01-academic-core/acceptance-03/initial/clean-08ca682.json) из чистых 5423b7a и 08ca682. Получены девять воспроизведений и девять успешных повторов. В рабочей миграции 0014_manifest исправлены избыточные чтения на первой массовой загрузке. Проверены переустановка, неизменность старых публикаций, 600 комбинаций сравнения областей и дозагрузка из отдельных файлов.

GitHub подтвердил продукт ca2276f и программу 51dd30b. В отдельных чистых копиях завершены четыре задания измерений, включая МГТУ. В рабочей [дозагрузке Campus](stage-05/05-01-academic-core/acceptance-03/comparisons/campus/test_feed.py) два вида и новая схема услуги добавлены после публикации исторического адаптера. Проведён повтор пяти проверок выпусков.

Сверены 4 096 вставок и точный повтор в обратном порядке. В проверке [0013](stage-05/05-01-academic-core/acceptance-03/comparisons/lookups-0013.json) получено 16 781 312 прочитанных кортежей при записи, в [0014](stage-05/05-01-academic-core/acceptance-03/comparisons/lookups-0014.json) 8 192. Состав и ссылки на субъект совпали.

Вне первоначального перечня приёмки 0014 воспроизведены нарушения AC-09 и AC-10. При наличии второй эквивалентной связи менялись привязка или число подтверждённых эффектов. Корректная цепочка из 65 слияний давала identity_cycle, а две классификации интервалов различались при перекодировке. Рабочее исправление идёт в 0015.

В [серии 0014](stage-05/05-01-academic-core/acceptance-03/initial/clean-ca2276f.json) пройдены 27 заданий и 222 теста в четырёх порядках. После повторного ревью подготовлена 0015 на 2ed6eb1. Локально пройдены наборы из 33, 74, 40, 63, 26 и 34 тестов, частично пересекающиеся. Проверены классификация пересечений, передача кодов двух поставщиков, карта подтверждений и команды установленной программы.

Чистые клоны 2ed6eb1 и a6ddb58 подтвердили парные сценарии 0012 и 0014, установку и контроль CLI. Подготовлен [русский практикум](stage-05/05-01-academic-core/acceptance-03/new-type.md) для нового типа из CSV с совпадающими кодами поставщиков.

На паре 2ed6eb1 / a6ddb58 в отдельных изолированных кластерах PostgreSQL 16.12 успешно завершены 21 прежняя проверка и 25 дополнительных тестов. Проверены два канала, новая поставка Campus, смешанное восстановление и физический PITR. [Практикум](stage-05/05-01-academic-core/acceptance-03/new-type.md) выполнен из пары 2ed6eb1 / 75d76fa.

Для [промежуточной 0015](stage-05/05-01-academic-core/acceptance-03/initial/clean-2ed6eb1.json) прошли 27 заданий и 240 продуктовых тестов в четырёх порядках. В дополнительных учебных примерах обнаружен [пробел подтверждения CSV](stage-05/05-01-academic-core/acceptance-03/initial/file-observations.json). Уточнено происхождение файлов в SDK на той же схеме 0015.

В [SDK cda2e91](https://github.com/artemnoor/andromeda/blob/cda2e91f975986e3e4cc92dd148d7002deec6e58/backend/db_v2/andromeda_db2/sources.py) введён проверяемый состав поставки с метками, временем и содержимым. Локально пройдены 54 теста и оба опыта с новым файлом. Исходная ошибка повтора сохранена отдельной программой для парной проверки.

Чистые cda2e91 и 83e419d дали 249 тестов при сборе и 26 проверенных различий с тремя ранними реализациями. Уточнена ревизия карт в дополнительных программах и контроль полноты парных отчётов.

Для итоговой пары `cda2e91` и `6c4f4b8` в чистых клонах подтверждены [сценарии 0012](stage-05/05-01-academic-core/acceptance-03/comparisons/cases.json), [0014](stage-05/05-01-academic-core/acceptance-03/comparisons/cases-0014.json) и [повтора метаданных](stage-05/05-01-academic-core/acceptance-03/comparisons/cases-files.json). Всего 26 различий. Подтверждены два примера для новых доменов и девять команд установленного пакета.

В [серии cda2e91](stage-05/05-01-academic-core/acceptance-03/initial/deadlock-cda2e91.json) три порядка прошли 249 тестов, в повторном 248 успешных и одна взаимная блокировка PostgreSQL при обновлении 0005→0015. Серия исключена из зачёта. Исправлен запуск Alembic, сохранены тела опубликованных миграций.

Обновлённая пара `ac5f417d057c88634491b15ff8811ac955bca56d` и `91c568191fdd8fbe9f5bdf7a37be23e512776626` проверена из двух новых клонов. [Оба прежних конфликта миграции](stage-05/05-01-academic-core/acceptance-03/comparisons/cases-migration.json) воспроизведены и исправлены. Семь отпечатков БД сохранены. Выбраны 256 продуктовых проверок.

Для `ac5f417` подтверждены 21 применимая внешняя проверка и ещё 25 сценариев. В независимой сверке по 66 таблицам [состав квитанций](stage-05/05-01-academic-core/acceptance-03/results/ac09.json) полностью совпал с [отдельной контрольной серией](stage-05/05-01-academic-core/acceptance-03/ac09_bmstu.json).

Для `ac5f417` получено [1 024 успешных выполнения](stage-05/05-01-academic-core/acceptance-03/results/suites.json) без пропусков. Подтверждены 256 тестов в четырёх порядках со сверкой всех позиций и сохранением прежних 96 и 249 случаев.

Для `ac5f417` получена [матрица 0015](stage-05/05-01-academic-core/acceptance-03/acceptance.csv). Подтверждены 21 локальный критерий. [Серия на 30 синтетических вузах](stage-05/05-01-academic-core/acceptance-03/comparisons/universities.json) завершена без отличий в записях и расхождения контрольных сумм. [Ограничения и стоимость](stage-05/05-01-academic-core/acceptance-03/performance.md) приведены с исходными измерениями.

Проверен опубликованный комплект `465b6dbb8387513c39eb79be764cda84c66e6dc4` с продуктом `ac5f417d057c88634491b15ff8811ac955bca56d` из новых клонов. Валидны 69 JSON, 268 ссылок и 28 отрицательных вариантов. При следующей ревизии этот результат остаётся отдельной точкой сравнения.

Для исходника `a12c29dd16d9fcaf4d8752bbc764c8f62cff4aed` опубликована 0016. [Промежуточные измерения](stage-05/05-01-academic-core/acceptance-03/0016/pilot.json) отделены от контрольных. Пошаговая инструкция проверена через установленный пакет. Добавление третьей таблицы сохраняет предыдущие редакции и все привязки.

В [опыте с общей БД](stage-05/05-01-academic-core/acceptance-03/0016/pilot-parallel.json) устранена коллизия ключа тестового источника для одноимённых поставок разных вузов. Изменения в `c9cc6a6` затрагивают только тестовую среду.

В [дополнительных опытах](stage-05/05-01-academic-core/acceptance-03/0016/independent-gaps.json) воспроизведены восемь отклонений на опубликованной `a12c29d`. Все 276 продуктовых тестов этой ревизии проходят во всех четырёх порядках. До повторной приёмки снимается положительная оценка затронутых сценариев AC-09, AC-10 и AC-21.

Для SDK 0017 подготовлена [программа работы с исходными ключами](stage-05/05-01-academic-core/acceptance-03/comparisons/onboarding.py). Проверки проходят через установленный пакет вне дерева продукта. Новые проверки базы данных выполняются отдельно.

Зафиксирован [прогон 0016](stage-05/05-01-academic-core/acceptance-03/0016/README.md) и отдельно [разработка 0017](stage-05/05-01-academic-core/acceptance-03/0017/pilot.json). Новая проверка публикации сопоставляет точный набор квитанций с замороженными версиями одного выпуска. У 1 459 квитанций и связанных утверждений контрольного МГТУ период не определён. Это указание неопределённости, запись даты путём догадки запрещена.

Опубликован продукт [723aded](https://github.com/artemnoor/andromeda/tree/723adedfc439d3f744a1d5190eb281f2e8233ab8/backend/db_v2). SHA подтверждён в отдельном клоне. [Повторное ревью](stage-05/05-01-academic-core/acceptance-03/final-review.md) и [неуспешная первая серия](stage-05/05-01-academic-core/acceptance-03/0017/pilot.json) сохранены. Полная контрольная приёмка проводится отдельно.

На чистых клонах 723aded и e146d12 сверены шесть серий из [каталога сравнений 0017](stage-05/05-01-academic-core/acceptance-03/0017/comparisons). Для 53 случаев получены исходная ошибка и успешная проверка на том же тестовом файле после исправлений. Воспроизведены загрузка Campus, два поставщика маршрутов и инструкция для самостоятельного подключения таблиц. Основные серии запущены отдельно.

Отдельный прогон поверх опубликованной 0017 выявил четыре необработанных варианта. Нужна поддержка одного исходного кода одновременно как ключа и ссылки. При сравнении идентификатора владельца загрузчик также ошибочно считал разными эквивалентные формы UUID. Доработка SDK не меняет схему PostgreSQL 0017.

Для трёх новых предметных типов проверена единая команда подготовки из TOML и CSV/TSV. Результат с 8 версиями и 30 квитанциями подтверждён локально. Устанавливаемый SDK dev18 совместим со схемой 0017. Выполняется раздельное ревью новых изменений.

На контрольной ревизии 723aded из опубликованных клонов завершены [27 заданий](stage-05/05-01-academic-core/acceptance-03/0017/results/run.json), включая 328 проверок в каждом из четырёх порядков. МГТУ сохранил результаты импорта и отпечаток. Актуальный продукт с дополнительной доработкой SDK [e436fbb](https://github.com/artemnoor/andromeda/tree/e436fbbfe73434d4b07b6c9a3fbc1d198abf7036/backend/db_v2) опубликован и повторно клонирован. Для него запланирован полный контроль на том же сервере PostgreSQL 16.12.

Завершён [контрольный цикл 0017](stage-05/05-01-academic-core/acceptance-03/0017/README.md) для продукта 723aded и исследовательской программы e146d12. Парные испытания подтвердили устранение 53 ранее воспроизведённых расхождений. Для четырёх последующих случаев с исходными кодами и владельцем и отдельной проверки диагностики требуется новая серия SDK.

Исследовательская [программа повторной проверки](stage-05/05-01-academic-core/acceptance-03/verify_pack.py) дополнена для SDK на e436fbb. Цикл 0017 сохранён на 275c571. В [независимом ревью SDK](stage-05/05-01-academic-core/acceptance-03/sdk-18/domain-review.md) перечислены воспроизведённые отказы и замечания по работе с таблицами.

Для пары e436fbb и fdd8af6 подтверждены результаты восьми сравнений с ранними ревизиями и установка SDK отдельно от исходников. Контроль схемы показал 68 неизменяемых файлов миграций по 0017 включительно.

Отдельно на e436fbb и fdd8af6 [развёрнут синтетический каталог](stage-05/05-01-academic-core/acceptance-03/sdk-18/verification.md#6-самостоятельная-проверка-111-типов-в-одной-бд) из всех 12 пакетов в одной базе. Выпуски сохраняются при расширении каталога со 2 до 111 типов.

Из чистых клонов e436fbb и fdd8af6 пройдены все четыре порядка по 349 тестов, 21 исторический сценарий и 25 внешних проверок. В отдельном локальном физическом восстановлении PostgreSQL 16.12 воспроизведён выбранный выпуск, сохранились содержимое и точность проверки.

Для e436fbb успешно завершены 27 заданий. Два независимых извлечения тех же журналов дали одинаковые байты всех 19 сводок. Восемь серий подтвердили по 58 ожидаемых отказов и успешных повторений. Проверяющая программа отвергла 60 искажённых сравнений, 7 некорректных записей, 18 посторонних дополнений и 46 вариантов с одним пропущенным отчётом.

**Итог Stage 05.1.3 для e436fbb.** [Сводка и границы](stage-05/05-01-academic-core/acceptance-03/sdk-18/README.md), [матрица](stage-05/05-01-academic-core/acceptance-03/sdk-18/acceptance.csv), [инструкция независимой проверки](stage-05/05-01-academic-core/acceptance-03/sdk-18/verification.md). Программа fdd8af6 на PostgreSQL 16.12. Локально выполнены 21 из 21 условий. Можно готовить предметные контракты следующих этапов. Для промышленного решения остаются ограничения исторических данных, реальных поставок и инфраструктуры.

Финальная проверка [сети обсерваторий](stage-05/05-01-academic-core/orbital-acceptance/TASK_STATE.md) начата на опубликованных e436fbb и 4c2c165. Используются синтетические данные и изолированные кластеры PostgreSQL 16.12.

В [независимом опыте с обсерваториями](stage-05/05-01-academic-core/orbital-acceptance/README.md) устранены расхождения предпросмотра, неполной карты и проверки идентичности. Продукт e436fbb неизменён.

Финальный повтор [Stage 05.1.3](stage-05/05-01-academic-core/orbital-acceptance/README.md) завершён. Все 27 заданий пройдены на e436fbb и 4c2c165. Опыт домена на b84fb53 дважды прошёл 9 проверок без изменений продукта. Сохраняется локальный вердикт по 21 критерию.

На базе e436fbb и 98d497e начата проверка SDK dev19. Новый синтетический домен [морского порта](stage-05/05-01-academic-core/sdk-acceptance/test_seaport.py) подключён через публичный API. Схема 0017 сохранена.

По результатам ревью SDK добавлены отказ для нескольких владельцев в упрощённой операции и повтор установки в незавершённое окружение своего проекта.

На чистой паре 5aaf7c3 и 0e71ee8 прошли отдельные проверки SDK из исходников и wheel, по 9, и повтор 9 проверок обсерваторий.

Итоговая [приёмка SDK dev19](stage-05/05-01-academic-core/sdk-acceptance/README.md) на 5aaf7c3 и 0e71ee8. Все 27 заданий пройдены, по 388 тестов в четырёх порядках. Сохранены 21 локальный критерий и ограничения прежних находок. Производственный допуск не оценивался.

SDK dev20. На основе 5aaf7c3 и fa006da реализованы локальный журнал карт, восстановление по фазам и явная область совместного владения. [Гастрольный фестиваль](stage-05/05-01-academic-core/festival-acceptance/DOMAIN.md) проверен локально.

По ревью SDK dev20 исправлены дата кандидата и конфликт ранее занятого ключа. Замена прерванного кандидата сохраняет состав закрытого импорта.

Итоговый кандидат d44e99c и сценарии 4aca2ab запущены из чистых опубликованных клонов. [Проверка карт](stage-05/05-01-academic-core/festival-acceptance/maps.json) дополнена воспроизводимым опытом хранения.

Итоговый [отчёт SDK dev20](stage-05/05-01-academic-core/festival-acceptance/README.md) фиксирует 27 успешных заданий на d44e99c и 4aca2ab из опубликованных чистых клонов, 397 тестов в четырёх порядках и проверку фестиваля из исходников и wheel. Оценка относится к локальному контуру PostgreSQL 16.12.
