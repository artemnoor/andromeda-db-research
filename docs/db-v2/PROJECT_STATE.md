# Андромеда DB 2.0 — PROJECT STATE

> **Актуализация Stage 03.1 (2026-12-16):** критические дефекты A–F внешнего ревью логической архитектуры воспроизведены, исправлены и перепроверены на изолированном PostgreSQL 16.12 (18/18 checks; server_version=16.12). Логическая модель: **16 модулей / 101 компонент / 207 отношений / 1202 строки атрибутов** (Stage 02 96/671/190/50/66 не изменялся). Проверки: validator 0 issues; full pytest **167 passed**; validator negative **41 passed** (22 старых + 19 новых); mutation **35/35 killed** (20 старых + 15 новых M21–M35); Stage 02 fresh **334 passed / 0 failed / 0 skipped**; preflight/checksums 0. Новые артефакты: `independent-review-response.md`, `counterexamples.csv`, `defects-and-fixes.csv` (D-01…D-23), `completeness-contract.md`, `concurrency-contract.md`, `canonical-ownership-review.csv`, `architecture-complexity-review.md`, `invariant-test-coverage.csv`, `mutation-classification.csv`, ADR-028…033; контракты 8 обновлены до 1.1.0; Stage 04 plan расширен EX-19…EX-28 + warm-up/окна/повторы/S17 protocol, 42 сценария; 24 обязательства пересмотрены. Оценка Stage 03.1: **96,20/100, CONDITIONAL GO к Stage 04, не production**. Открытые ограничения: T45/S15-S19/S17 нагрузка и реальные тарифы, полные ИТМО/УрФУ, реальное соглашение, taxonomy migration, 18 conceptual/partial, production clean-deploy parity/backup/RPO/RTO, Directus/Playwright/legal retention, owner/DBA bypass и residual network window. Production/backend/UI/Stage04/Stage05 не изменялись; локальные пути/секреты не публикуются.


> Обновляется по мере выполнения этапов. Перед продолжением после сжатия контекста читать вместе с `DECISIONS.md`, `OPEN_QUESTIONS.md`, `stage-01/PROGRESS.md`, `stage-02/PROGRESS.md` и `stage-03/PROGRESS.md`.

## Текущий этап

**Stage 05.2.10.** [Заключительная локальная приёмка ADM](stage-05/05-02-FINAL.md). Поставка 0.3.0.dev7 и миграция 0023 сохранены. Для ЕГЭ по физике ННГУ 04.05.01 подтверждён эффективный минимум 41. У ИТМО сверены 29 строк подписанного приложения по СПО. На стенде проверен запрет записи до синхронной замены и сохранение данных при втором отказе. D-141–144, остатки Q-074 и Q-076.

**Stage 05.2.9.** [ADM 0.3.0.dev7](stage-05/05-02-09-adm/README.md), миграция 0023. DB 2.0 сохраняет параметры защищённого подключения и проверяет маршрут мигратора. На лабораторном стенде PostgreSQL 16.12 и pgBackRest дважды проверены шифрованные копии, ограждение и переключение синхронной реплики, архивное восстановление и восстановление новой ветки WAL. Прошло 477 тестов продукта. Для эксплуатации нужны паспорт площадок и утверждённые цели владельца. D-138–140, Q-074 и Q-076.

**Stage 05.2.8.** [ADM 0023](stage-05/05-02-08-adm/README.md), пакет 0.3.0.dev6. Устранены блокировка чтения публикацией и дефекты раскрытия статистики. На изолированном PostgreSQL 16.12 проверены обновление заполненной 0022, отзыв полномочия, аварийное завершение, ручное переключение синхронной реплики и PITR. Полная регрессия прошла 471 тест. D-135–137, Q-074 и Q-075.

**Stage 05.2.7.** [ADM 0022](stage-05/05-02-07-adm/README.md), пакет 0.3.0.dev5. Зафиксированы 16 источников ИТМО, НИУ ВШЭ и ННГУ. Проверены 119 маршрутов и 65 516 синтетических граничных сценариев. Подтверждённое отсутствие экзамена отделено от пробела, добавлен расчёт достижений по группам. Порог ННГУ по 18.03.01 поддерживает документированный переход 40 → 41. Для 04.05.01 две редакции удержаны. [Проверки](stage-05/05-02-07-adm/verification.json). D-132–134, Q-074.

**Stage 05.2.6.** [ADM 0021](stage-05/05-02-06-adm/README.md), пакет 0.3.0.dev4. Реализованы отдельная политика отложенного принятия, совместное списание прав и доказуемое разбиение массового линейного расчёта. На PostgreSQL 16.12 через API проверены 1 000 заявлений и 600 назначений. Для 12 000 связанных альтернатив подтверждён единственный оптимум проверенного класса. [Результаты](stage-05/05-02-06-adm/verification.json). Остаток Q-072 и границы контракта отражены в Q-073. Решения D-129–131.

**Stage 05.2.5.** [ADM 0020](stage-05/05-02-05-adm/README.md), пакет 0.3.0.dev3. В DB 2.0 добавлены V/K-срезы каталога, связь с IDN и составные льготы по одному праву. Проверены обновление заполненной 0019, неизменность сертификата, конкуренция с отменой слияния и обратная совместимость SDK. [Результаты](stage-05/05-02-05-adm/verification.json). Границы локальной реализации в Q-072, решения D-126–128. [Прогресс Stage 05](stage-05/PROGRESS.md).

**Stage 05.2.4 · 21.12.2026.** [ADM 0019](stage-05/05-02-04-adm/README.md) проверен локально в DB 2.0 на PostgreSQL 16.12. Рабочая ветка codex/stage-05-2-4-adm, пакет 0.3.0.dev2. Общий расчёт и атомарная запись двух владельцев проверены на синтетике в одной БД. [Протокол испытаний](stage-05/05-02-04-adm/verification.json) охватывает 450 тестов продукта по группам, 23 повтора на установленном пакете, 12 тестов контракта, прежний SDK, нагрузку и восстановление. [Ограничения Q-070](stage-05/05-02-04-adm/coverage.md) сняты частично. Полная приёмка и реальная кампания остаются открыты. D-123–125, Q-071. [Прогресс Stage 05](stage-05/PROGRESS.md).

**Stage 05.2.3 · 21.12.2026.** [Реализация ADM 1.0 и проверка интеграции](stage-05/05-02-03-adm/README.md) в отдельной копии продукта от d44e99c. Ветка codex/stage-05-2-3-adm, миграция 0018_admission, локальный пакет 0.3.0.dev1. Проверены 397 прежних и 37 новых тестов раздельными прогонами на PostgreSQL 16.12. [Протокол](stage-05/05-02-03-adm/verification.json). Для одной замкнутой группы доступен проверенный расчёт. Реальные анкеты и межвузовская фиксация остаются закрыты. D-120–122, Q-070. При продолжении читать [прогресс Stage 05](stage-05/PROGRESS.md).

**Stage 05.2.2 · 21.12.2026.** [Проект контракта ADM 1.0](stage-05/05-02-02-adm/README.md) готов для независимого ревью и реализации. Основа — редакция 8, Stage 03.1 и Stage 05.1.3. [Проверены](stage-05/05-02-02-adm/verification.md) 17 компонентов, изолированная модель пересмотра и сводная публикация на двух версиях SDK. В контракте устранена блокировка подтверждённого отзыва после спора. Решения D-117–119, ограничения Q-069. Продукт и рабочие БД не менялись. При продолжении читать [прогресс Stage 05](stage-05/PROGRESS.md).

## Исторический срез Stage 03.1

**Stage 03 — логическая архитектура данных: завершён (2026-12-15), CONDITIONAL GO (96,20/100; Stage 03.1); Stage 04 не начат.** Stage 01 завершён ранее в доступном безопасном объёме для публичной Андромеды `70d780f` / `v1.0.1` (17 миграций, head `d1f4c7a92b60`); исторический снимок `1183cfc` сохранён в `stage-01/historical/snapshot-1183cfc/`. Stage 02 опубликован в ветке `db-v2/stage-02-domain-model` от `d657348`; Stage 03 опубликован в ветке `db-v2/stage-03-logical-architecture` от Stage 02 `57d023dcbe33d27999d93624cdde00a0b5060d3e`. `main` и `stage-01…stage-11` не изменяются; deployment не запускается; продукт не изменялся. Перед началом Stage 03 выполнен quality gate Stage 02: свежий pytest 334 passed/0 failed/0 skipped (исторический `stage-02/raw-results/pytest.txt` с 311 не изменялся); checksums 0 errors; validate_model 0 issues.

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

## 21.12.2026 · Stage 05.2.1
Актуальное продолжение после Stage 05.1.3 проверено отдельно на research 98d497e и product e436fbb. [Исследование приёма](stage-05/05-02-01-admission/README.md) охватывает МГТУ и четыре других вуза. При сверке с приложением 1 выявлены расхождения в 28 из 82 строк. Предложены раздельные контракты допуска, баллов, ранжирования и распределения. [Проверки и ограничения рабочей копии](stage-05/PROGRESS.md). Реализация ADM и production не затрагивались.

### Продолжение 05.2.1
[Сверка двух вузов](stage-05/05-02-01-admission/cross-check/README.md) охватила 19 опубликованных приложений МГТУ и все 14 профилей бакалавриата и магистратуры Иннополиса в открытом разделе 2026/27. [Редакция 2](stage-05/05-02-01-admission/architecture.md#revision-2) уточняет границы доказательства, область маршрута, движение мест и календарь. Статус — предложение. Условия дальнейшей проверки в Q-062. Рабочие БД и продукт без изменений.

### 21.12.2026 · Stage 05.2.1, PostgreSQL
[Физический стенд](stage-05/05-02-01-admission/postgres/README.md) на PostgreSQL 16.15 прошёл 12 конкурентных сценариев и повторный расчёт 29 ревизий в исходной и восстановленной БД. [Редакция 3](stage-05/05-02-01-admission/architecture.md#revision-3) уточняет границу блокировки, регистрацию отзыва и расходование права. Проверен один маршрут на синтетических заявлениях. Открыты Q-061–063. Стенд автономный, продукт и рабочие БД не изменены.

### 21.12.2026 · Stage 05.2.1, общие места
[Расширение стенда](stage-05/05-02-01-admission/postgres/shared.md) проверило четыре конкурса, два пула, три канала и три испытания в 73 синтетических сценариях. В 62 случаях зафиксирован список, 11 оставлены открытыми. [Редакция 4](stage-05/05-02-01-admission/architecture.md#revision-4) определяет область совместного расчёта, правила сравнения и подтверждение полноты. D-112, Q-064. Без изменения продукта.

### 21.12.2026 · Stage 05.2.1, пересечения и независимые версии
[Стенд PostgreSQL](stage-05/05-02-01-admission/postgres/constraints.md) воспроизвёл прежнюю остановку в цикле 15 и подтвердил единую итоговую карту. Из 75 циклов закрыты 47, 28 остановлены. Испытаны пересекающиеся ограничения совместного зачёта и граф версий заявлений. [Редакция 5](stage-05/05-02-01-admission/architecture.md#revision-5), D-113 и Q-065 уточняют область доказательства. Продукт и рабочие БД сохранены.

### 21.12.2026 · Stage 05.2.1, основания, масштаб и идентификаторы
[Стенд PostgreSQL и HiGHS](stage-05/05-02-01-admission/postgres/debit.md) проверил выбор одного основания, совместный зачёт квот, расчёт до 30 000 переменных, изменения полей и сопоставление внешних ID. Совпадение с перебором на 90 малых наборах. [Редакция 6](stage-05/05-02-01-admission/architecture.md#revision-6), D-114, Q-066. Продукт и рабочие БД не изменялись.

### 21.12.2026 · Stage 05.2.1, общие права и контроль выдачи
[Прототип PostgreSQL](stage-05/05-02-01-admission/postgres/ledger.md) проверил совместное расходование права разными конкурсами, возврат места, независимое подтверждение карты и исправление ID. В двух запусках совпали снимки и ответы. После восстановления сверены 80 сертификатов. [Редакция 7](stage-05/05-02-01-admission/architecture.md#revision-7), D-115, Q-067. Рабочие БД и продукт без изменений.

### 21.12.2026 · Stage 05.2.1, итог исследования
[Приёмка ADM](stage-05/05-02-01-admission/ACCEPTANCE.md) пройдена на изолированном стенде. 7/7 проверок, включая повторную сборку по 48 позициям корпуса и тестовое расширение SDK на e436fbb. [Редакция 8](stage-05/05-02-01-admission/architecture.md#revision-8) готова для проектирования 05.2. Исправлена проверка совместимости реестров Stage 01 и 03, исторические данные сохранены. D-116, Q-068. Продукт и рабочие БД без изменений. Утверждение правил кампании и промышленное внедрение остаются отдельными задачами.


## Stage 05.2.11 · Независимое ревью и повторная приёмка

Лабораторные Stage 05.2.2 и Stage 05.2 завершены. SDK `0.3.0.dev8`, PostgreSQL `0023_adm_disclosure`. Снимок продукта `a48a11d34de856b23b426d22fa27fdf0ba72c6f6`. На PostgreSQL 16.12 прошли 505 тестов продукта, из них 102 ADM. Пройдены 35 проверок контракта, 11 проверок чистой установки wheel, 8 исходных дополнительных сценариев на исходниках и wheel, 648 синтетических комбинаций допуска, 12 сценариев конкурентных транзакций и 2 исторические интеграции SDK. [Результаты и команды](stage-05/05-02-11-adm/README.md)

Решения D-145–147 фиксируют детерминированную доставку, сохранение квитанций и строгий исполняемый контракт. Q-074 и Q-076 сохраняют ограничения кампании и эксплуатационной приёмки. Stage 05.3 ожидает отдельного запуска.


## Stage 05.2.12 · Итоговая лабораторная приёмка

Лабораторная Stage 05.2 и контракт Stage 05.2.2 закрыты. Для лабораторного перехода к Stage 05.3 данных достаточно. Product `47ae8b9d51afc7a1f945c8be514f8e705bf87b4c`, SDK `0.3.0.dev9`, PostgreSQL 16.12 и миграция `0023_adm_disclosure`. Подтверждены 520 тестов DB 2.0, включая 117 ADM, 35 тестов контракта, четыре новые и восемь прежних независимых проверок на исходниках и wheel, 720 дополнительных перестановок, обновление реальных файлов dev7 и dev8 и восстановление после прерывания. [Протокол приёмки](stage-05/05-02-12-adm/README.md)

Приняты D-148–150. Эксплуатационный статус задают Q-074 и Q-076.


## Stage 05.2 · Финальная лабораторная приёмка

Лабораторная Stage 05.2 и контракт 05.2.2 закрыты. Для лабораторного перехода к 05.3 данных достаточно. Product `2ce3966f9b9c5c44b888082d667a570022b84d96`, SDK `0.3.0.dev10`, PostgreSQL 16.12, миграция `0023_adm_disclosure`. Исправлены R1b и R2b, ранние проверки сохранены. Из опубликованных клонов прошли 545 тестов DB 2.0, включая 142 ADM, 35 тестов контракта, 81 пакетная проверка, 960 прежних порядков доставки и 8 192 проверки графа. Сохранены квитанции физических очередей dev7, dev8 и dev9. [Финальная матрица](stage-05/STAGE-05-2-FINAL-ACCEPTANCE.md)

Приняты D-151–153. Q-074 и Q-076 задают нормативные и эксплуатационные ограничения.


## Stage 05.3.1 · Планы и карьерные свидетельства

Лабораторный старт из принятых Product 2ce3966f9b9c5c44b888082d667a570022b84d96 и Research b3d3d315106be0d56bc7cfaf69880914f143358a, SDK 0.3.0.dev10, PG 16.12, миграция 0023_adm_disclosure. Ветка codex/stage-05-3-1-curriculum-careers. Зафиксированы до контроля модель, правила, тесты и основной корпус, коммит dec2e92e754961ad223ac2606e04aeadc00ad6b5.

Исследованы 11 программ с полными опубликованными планами, 22 редакции в 16 файлах, четыре вуза с полными планами и публичная схема ИТМО. Проверены три роли с частичными учебными связями и контроль РУДН. Статус CONDITIONAL GO для следующего лабораторного шага. Вопросы D-154–156 и Q-077–079. [Отчёт](stage-05/05-03-01-curriculum-careers/README.md) · [Матрица](stage-05/05-03-01-curriculum-careers/ACCEPTANCE.md)

## Stage 05.3.1-R · Лабораторный повтор

Исполняемый Research `c90e2b18522ce9a78a59320b34b2d1746bf6f440`, Product `2ce3966f9b9c5c44b888082d667a570022b84d96`, dev10, PostgreSQL 16.12. [Независимая матрица](stage-05/05-03-01-curriculum-careers/remediation/REPORT.md)

Исправлены R1–R5. Прежний корпус повторён отдельно. Добавлены четыре полных плана двух программ ТУСУРа, 258 листовых компонентов, 393 вхождения и одно частичное карьерное основание. Исходный выпуск и действующие решения проверены отдельно. 19 тестов Research и 338 Product прошли. Сверены 21 поставка, 147 таблиц и 12 сценариев пересчёта.

05.3.1 закрыт лабораторно. AC-04 частичный по Q-078. Переход к 05.3.2 допустим в пределах текущего корпуса по отдельной постановке. Stage 05.3 остаётся открыт.

Исследованы 11 программ с полными опубликованными планами, 22 редакции в 16 файлах, четыре вуза с полными планами и публичная схема ИТМО. Проверены три роли с частичными учебными связями и контроль РУДН. Статус CONDITIONAL GO для следующего лабораторного шага. Вопросы D-154–156 и Q-077–079. [Отчёт](stage-05/05-03-01-curriculum-careers/README.md) · [Матрица](stage-05/05-03-01-curriculum-careers/ACCEPTANCE.md)

## Stage 05.3.2 · Актуальный выпуск и адресный отбор

Первый лабораторный срез от `c90e2b1`. Исполняемый Research `48e7db2902a242f35fd68021f42cd7ef31f40852`, Product `2ce3966`, SDK dev10 и PostgreSQL 16.12. Текущий каталог сохраняет ревизии локально. Отзыв блокирует устаревшее чтение и активацию, пересобранный выпуск восстанавливает текущую выдачу. Старый выпуск воспроизводится.

23 теста прошли из чистого локального клона. На 162 парах совпали 12 прямых проверок и соответствующие сценарии от выпусков. 21 поставка прошла откаты, рестарт и повторы. Q-078 отдельный. [Отчёт](stage-05/05-03-02-career-operations/README.md)

## Stage 05.3.2 · Реализация

На базе опубликованного отчёта 05.3.1-R перенесён первый лабораторный срез, с сохранением решений D-157–161 и прежних результатов. Матрица зафиксирована до правок. Исправлен расчёт выбора, сравнение редакций, определение области пересчёта и строгая проверка ревизий. Добавлена схема Curriculum, публичный двоичный SDK, каталог и выпуск в PostgreSQL. [Команды и границы](stage-05/05-03-02-career-operations/IMPLEMENTATION.md)

## Stage 05.3.2 · Готовность к независимой лабораторной приёмке

Испытаны Product a7c11392fc5bf749ede102a0c50358064ba52855, SDK 0.3.0.dev11 и PostgreSQL 16.12. Окончательный код Research 323dbefeee82d848e0457e6037581225ec8c39a2. Прошли 547 тестов Product, 37 Research, 21 стресс-поставка на 158 таблицах, 12 прежних сценариев и отдельная сверка продуктовой проекции. R1b и R2b устранены. Q-078 остаётся отдельной задачей. [Итоговый отчёт](stage-05/05-03-02-career-operations/implementation/REPORT.md)

## Интеграция RC · Входной контроль 26.12.2026

Из одной пары опубликованных клонов 05.3.2 повторены 547 тестов Product и 37 Research по именам, 21 поставка на 158 таблицах, проекции и карантин. [Условия](stage-05/integration-rc/protocol.md) и [результаты](stage-05/integration-rc/baseline.json). Начата изолированная интеграция в штатное приложение. Внешнего допуска нет.

## Интеграция RC · Первый общий стенд 26.12.2026

Загружены демонстрационный и полный каталоги. Второй включает 36 карточек семи организаций, 26 планов и одну сетку ИТМО. API и браузер работали с PostgreSQL 16.12 через новый режим `db2`. В [первом замере](stage-05/integration-rc/initial.json) карточка и сравнение вышли за целевой p99. Это промежуточный опыт до оптимизации.

## Интеграция RC · Целостность публикации 26.12.2026

В Product `e3af5f94fbe96b14a6c404f265a42b710823d24f` проверены блокировки активации, постраничная выдача и обновление источника. Установлена свежая схема 0026, полный импорт за 162 с. [Независимые контрпримеры и повтор](stage-05/integration-rc/independent/architecture-review.md).

## Интеграция RC · повтор независимых проверок 26.12.2026

Product `a63962b22a82b772b7ed468d55b49f9f0eff6d13`, SDK 0.4.0rc1, схема 0026_compat. Две сборки и пробная установка из локальных клонов дали SHA-256 `9b0ed00f79974827faacfcaa9eb044cc1837de69436fb26a97e08426e7cda2bf`. Демо загрузилось за 37 с после 66 с установки. Проверено 177 таблиц. [Матрица](stage-05/integration-rc/acceptance.csv) до проверки из GitHub.

## Интеграция RC · 26.12.2026 · каталог, право выдачи и восстановление

В Product `d7a81376cb0caced72336fd349e187f6b8b4fca1` подготовлены изменения каталога, профтеста и шлюза выдачи. На пути к этой версии собран SDK 0.4.0rc1 `34e2575a4061ae6b4c482a8fe0596f92b425aaaafa78ae33853b64ba263c3387`, на пустом экземпляре 179 прикладных таблиц. [Материалы ТвГУ](stage-05/integration-rc/data/tver-control/README.md) отделены от семи вузов основного снимка. [Требования входа 05.8](stage-05/integration-rc/independent/gates/review.md) остаются открытыми.

## Интеграция RC · 26.12.2026 · версии в пределах года и повторная установка

Product [fbaf246](https://github.com/artemnoor/andromeda/commit/fbaf2464c4cbc321057b9e69de5720129ff6f5d4) и Research 3c7e5d8 с последующими локальными изменениями. SDK 0.4.0rc1, сборка `226ed1ff65b3312ec44d46bbe8d7b783f66526159e0f8682dc2532ea38b36240`, голова `0026_compat`. Зафиксированы [два слепых чтения ТвГУ](stage-05/integration-rc/data/tver-control/README.md), [проверка ЛЭТИ](stage-05/integration-rc/data/etu/README.md), [условия допуска](stage-05/integration-rc/independent/gates/obligations.csv). Для итоговой приёмки нужны повтор из чистых опубликованных клонов, длинные окна и финальный контроль независимого разработчика.

## Интеграция RC · 26.12.2026 · независимая сверка правил и общего доступа

Product [64f4163](https://github.com/artemnoor/andromeda/commit/64f4163531a4b83b285228332b54d7ed6b0915c6), SDK 0.4.0rc1, локальный wheel `84f9ba2d01737dd2e31ace5249ca8ac94a44e5a95c8a29c860a7af7664c734f0` и `0026_compat`. [Сверка контракта Stage 03](stage-05/integration-rc/parity/README.md), [проверка переноса WAL](stage-05/integration-rc/pitr/README.md), [интеграционные тесты старого приложения](stage-05/integration-rc/api/LEGACY.md). Ветка промежуточная. Срезы разработки имеют разные входы, окончательный повтор проводится отдельно.

## Интеграция RC · 27.12.2026 · редакции, первоначальная проверка целой поставки

Product [361ad7e](https://github.com/artemnoor/andromeda/commit/361ad7e5d2675ca5b4ecfdd682292810d2f751d8), SDK 0.4.0rc1, локальный wheel `58fa85bcde10f7d056024ad7078ed8be980e68b2535383df33f8123572d50c0c`, голова `0027_review`. Две развёртки PostgreSQL 16.12 совпали. В базовой установке 215 прикладных таблиц и 1 760 столбцов, включая 35 новых таблиц. [Изменения после независимой инвентаризации](stage-05/integration-rc/parity/changes-0027.md), [проверка спорных фактов](stage-05/integration-rc/independent/review27/README.md), [повторное чтение МГТУ](stage-05/integration-rc/parity/implementation.md), [диагностика HTTP](stage-05/integration-rc/http_matrix/PILOTS.md). Идёт подготовка чистого повтора из GitHub. Производственный допуск остаётся закрытым.

## Интеграция RC · 27.12.2026 · независимая проверка перед публикацией

После [независимой проверки](stage-05/integration-rc/validation/README.md) подготовлен Product [84d457e](https://github.com/artemnoor/andromeda/commit/84d457e0e57bba93f033cf54c1feb36d53854f98), SDK 0.4.0rc1, голова 0027_review, SHA-256 локального wheel `f09fc262c2746062594145d8c398d459c33ba68b6ea931ea22ae7de2d6a08709`. Независимый сбор дал 831 имя Product в 90 модулях. [Входная приёмка по именам](stage-05/integration-rc/independent/entry-suites/report.md) подтверждена отдельно. Локально повторены 103 проверки затронутых модулей, по 287 проверок интерфейса в двух режимах, поставка 40 карточек и восстановление. Полная проверка из двух опубликованных клонов, нагрузочные окна и заключительная независимая приёмка ещё впереди.

## Интеграция RC · 27.12.2026 · после первой публикации

[Сверка RC1 и исправления RC2](stage-05/integration-rc/validation/RC2.md). Комплект 0027 из двух опубликованных клонов прошёл оба порядка 831+37, но независимые проверяющие обнаружили обход отзыва и повторного импорта. В рабочей версии d9ba36f, SDK 0.4.0rc2, новая миграция 0028 сохраняет неизменными существующие версии и запрещает конфликт идентичностей. До следующей публичной приёмки воспроизведено неполное чтение каталога при появлении новой ревизии учебного плана.

## Интеграция RC · 27.12.2026 · каталог, места и расширения

[Проверки RC3 и RC4](stage-05/integration-rc/validation/RC4.md). Product `dbe2783c990086224517d961bb4bdd2cc7682440`, SDK `0.4.0rc4`, 0030_registry_gate, 216 штатных прикладных таблиц. Сборка дважды дала `fded7a7132b0ff1932966aa550a9fff04676cf20ee5059930b656f48a7fb2195`. Новые условия проверяются после восстановления, блокируются недоказуемые итоги по местам и запись новых типов без решения. На этапе разработки прошли обе миграционные репетиции. Их результаты отделены от следующей публикации и допуска владельца.

## Интеграция RC · 27.12.2026 · общий период и повторная проверка ссылок

[Повтор после замечаний](stage-05/integration-rc/validation/RC5.md). Product `f2a653dcb69020f4c9f4a33ab5c1ffb948722c0b`, SDK `0.4.0rc5`, миграция 0031_catalog_interval. Два совпадающих wheel SHA-256 `ff759b2b03f84bcb02cece2d12a5dcca14f51d4f207082f1f4fbe4aa7b15679a`. Восемь карточек и 216 таблиц проверены другим исполнителем на RC4. Для RC5 требуется запуск на новой опубликованной паре.

## Интеграция RC · 27.12.2026 · конкурентная запись и согласование типа

В прямом порядке 0030 прошёл 841 тест из 842. Независимая установка 0031 и демо с восстановлением 216 таблиц завершены. [Разбор](stage-05/integration-rc/validation/RC6.md) содержит повтор взаимной блокировки и результаты 0032. У Product `beca12649d75403afd9dc7bff7387c813008c260` SDK 0.4.0rc6. Из-за дополнительного случая с публикацией словаря финальная приёмка отложена до исправления.

## Интеграция RC · 27.12.2026 · общая транзакция словаря и повтор поставки

[Проверки 0033](stage-05/integration-rc/validation/RC7.md). Опубликован Product `73ec2ac606fff2e5c7a01e0fcb197f6f4c8f54bf`, SDK 0.4.0rc7, wheel SHA-256 `789409096d963521018f1920f6e4b7a45f99a78f5d0953bf4dc3da4f1ee28e91`. В поимённом списке 865 тестов из 94 модулей Product. Для итоговой приёмки нужны оба порядка и 37 проверок Research в каждом из них.

## Интеграция RC · 27.12.2026 · фильтры вуза и года

В H5 независимая установка SDK 0.4.0rc7 прошла, первый запуск демо остановился при проверке СПбПУ. [Расследование и повтор](stage-05/integration-rc/web/filters.md) выявили ошибку измерения и потерю пользовательского фильтра при быстрых изменениях. Исправлен Product `661f51e53ec67d3d775019b8430a934140ae31e1`. Сервер и SDK неизменны. [Независимая сверка](stage-05/integration-rc/independent/rc7-final/review.md) охватывает 42 поля прежнего остатка.

## Интеграция RC · 27.12.2026 · проверка редакций и происхождения

В H6 независимая установка и демо прошли, а полная команда остановилась на 23-м шаге при проверке порядка транзакций 0033. На Product `8545499edd51b33a2c0a8ee8d2ef965503191d97` выпущены SDK `0.4.0rc8` и миграция `0034_integrity`. Добавлены ограничения происхождения, неизменности таксономии, редакций приёма и решения о цене. [Протокол RC8](stage-05/integration-rc/validation/RC8.md) разделяет эти срезы. Кандидату предстоит запуск из двух новых клонов.

## Интеграция RC · 27.12.2026 · единое время и порядок категорий

В H7 независимая установка и демо из двух чистых клонов прошли. При обратном порядке тестов полного запуска профтест v2 отличался от v1 завершением долей секунды. В таксономии воспроизведены коллизии порядковых номеров. На Product `1b4275be1fd823471767a46f5cd928d724f50edd` версия `0.4.0rc9` и миграция `0035_taxonomy_order` устраняют оба нарушения. [Протокол RC9](stage-05/integration-rc/validation/RC9.md). Повторить запуск с чистой парой.

## Интеграция RC · 27.12.2026 · квитанции и полнота сведений о местах

По результатам H8 и независимой проверки добавлен Product `ff622afbde15aae7a487615293b9d7473b014064`, SDK `0.4.0rc10`, миграция `0036_receipt_contract`. Устранены выдача точного числа при неполном соответствии области, зависимость новых квитанций от часового пояса, расхождение контрольной суммы и ошибки счётчиков манифеста. [Проверки до публикации Research](stage-05/integration-rc/validation/RC10.md). Приёмку этой пары провести заново.

## Интеграция RC · 27.12.2026 · чтение сеток, кандидаты и поиск

H9 воспроизвёл приложение и SDK `0.4.0rc10` с миграцией `0036_receipt_contract` из GitHub. После двух независимых чтений ТвГУ исправлена привязка фрагментов сводной строки к столбцам. Product `5d173f1bad60d7243102d50a4112d3da2ef0fccb` добавляет явный переход к поиску по МГТУ и сохраняет выбор при отложенной навигации. В программу включены дополнительные S10 и S13. [Отказы и повторы](stage-05/integration-rc/validation/H9.md). Итоговую приёмку повторить на новой опубликованной паре.

## Интеграция RC · 27.12.2026 · хронология подтверждений

H10 независимо установлен и проверен в браузере на двух наборах. После воспроизведения случая INV-TMP-003 испытание завершено между заданиями. Product `f97741b9005de65b7619ad95d8597e281f1d1d9c` выпущен в рабочую ветку с SDK `0.4.0rc11` и новой миграцией `0037_evidence_order`. [Контрпримеры и повтор](stage-05/integration-rc/validation/RC11.md). Для этой пары требуется новая итоговая приёмка с GitHub.

## Интеграция RC · 27.12.2026 · независимые рабочие места

H11 установил SDK `0.4.0rc11` с `0037_evidence_order` из двух клонов, проверил демо и выявил повторный показ старого основания после отказа при выборе. Product `15a0b2434ea47199aa07965994cfd14b4fa2684a` исправляет это поведение и поддерживает возврат спорного черновика после перезагрузки. В примере ННГУ уточнены границы трёх групп. [Протокол H11](stage-05/integration-rc/validation/H11.md). Изменения требуют нового полного прогона.

## Интеграция RC · 27.12.2026 · отзыв и переключение

H12 остановлен после проверки причины отзыва и трёх ошибок в регрессии. Product `8b1977070054315c45a3931a9950b8a53b2d00ea`, SDK `0.4.0rc12`, схема `0039_taxonomy_guard`. [Перечень изменений и воспроизведённые отказы](stage-05/integration-rc/validation/RC12.md). На этой версии предстоит повторить полную приёмку и обе серии нагрузок из опубликованных клонов.

## Интеграция RC · 27.12.2026 · независимая установка и замеры

В H13 независимая установка и демо прошли. Сборка GitHub и общий серверный набор остановились на тесте предупреждения. Product `0c9f46dd5c3b1d38aa3100db58b9b0701a32720e` изолирует уровень журнала при разборе PDF в тестах и исправляет ложный конфликт при вводе номера выпуска. [Основания изменения и повторы](stage-05/integration-rc/validation/H14.md). Пакет остаётся `0.4.0rc12`, миграция `0039_taxonomy_guard`.

## Интеграция RC · 27.12.2026 · решения по снимку МГТУ

[RC13](stage-05/integration-rc/validation/RC13.md) на Product `7aa2514afa5a527a564e5736c80244d8f630b12b` вводит `0040_compat_decision` и SDK 0.4.0rc13. Две сборки совпали, SHA-256 `f77977ea6ffe9e2a21828a96c3c548488782c94d56dee6d5dc914dc8b65366d5`. В разрабатываемой поставке проверены 218 прикладных таблиц и история решений при двух последовательных восстановлениях. Для итогового решения нужна новая пара клонов.

## Интеграция RC · 27.12.2026 · срок доступа при отправке ответа

Product `3e189f1849e4ff88dfe6d349d368d84875b800c6`, SDK `0.4.0rc14`, миграция `0041_delivery_deadline`, SHA-256 wheel `af662f3ce24b2ad105795f8d1b6f220d856f9941fc504c3f17cea5db86ca26f4`. [Входные результаты H15 и изменения](stage-05/integration-rc/validation/RC14.md). Пара H15 не принята из-за отказа проверки реальной блокировки и просроченной выдачи. Готов контроль H16 с новой установкой и независимым повтором.

## Интеграция RC · 27.12.2026 · согласование восстановления

Product `63b74be465ee54713b29efa3b8408939df0889dd`, SDK `0.4.0rc15`, миграция `0042_result_seal`, SHA-256 wheel `ed5575ba12a61c9b6b1e7b79c50ed2bc45b568b6ff1d33a46926eff901b99889`. Исправлен отказ при восстановлении H16. [Исполняемый срез RC15](stage-05/integration-rc/REPORT.md) подготовлен к локальному запуску. Владелец ограничил завершение эксперимента исправлениями, публикацией и локальным запуском.

## Интеграция RC · 27.12.2026 · локальный запуск H17

[Итог RC15](stage-05/integration-rc/REPORT.md). Проверены опубликованные Product `63b74be465ee54713b29efa3b8408939df0889dd` и Research `437d5d35ad2c0f0640fe3e558949237b89fb9794`. Две установки из GitHub, независимая демонстрация, каталог из 40 карточек семи вузов, оба обновления и восстановление прошли. Приложение запущено на отдельной чистой базе. Локальный эксперимент завершён по указанию владельца. Полная приёмка и переход к 05.8 остаются открытыми.
