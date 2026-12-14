# Stage 01 — PROGRESS

Легенда: [x] выполнено, [~] в работе, [ ] ожидает.

## 0. Подготовка
- [x] Изучены рабочая копия исследования, README, этапы 1–11.
- [x] Зафиксирован commit SHA проверенного исходного кода (`1183cfcdee9e6673824720daddf6d68b12d897a8`, 2026-10-27) и сверено соответствие публичной Андромеде `v1.0.1` (`70d780f`, 2026-12-12).
- [x] Созданы `db-v2/**` и `db-v2/AGENTS.md`.
- [x] Проведены безопасные проверки на локальных read-only копиях PostgreSQL 17; production не опрашивался.

## 1. Инвентаризация физической БД
- [x] Извлечены объекты из 16 Alembic-миграций и 81 ORM-модели; получена фактическая метадата head `a419d3e81b7c`.
- [x] Сверено ORM ↔ head БД: полное совпадение (кроме служебной `academic_data_alembic_version`); `alembic check` — no new operations.
- [x] Сверено с локальным снимком `de41afbb52c8` (76 таблиц): 163 отличия (6 таблиц, 65 колонок, views/read-model/роли и др.).
- [x] Созданы `schema-inventory.csv` (1887 объектов), `schema-columns.csv` (727), `schema-tables.csv` (196), `migrations.csv` (16), `schema-diff-head-vs-local.csv`.

## 2. Предметные данные
- [x] Разобраны `data/bmstu-2026` (28 JSONL), ORM, API DTO, frontend.
- [x] Создан `entities.csv` (32 логические сущности проверенной системы) с явными «есть/частично/нет».
- [x] Зафиксированы отсутствующие/частичные сущности: филиалы (строка), продвижение направлений, аккаунты/роли, аналитика в БД, серверный профтест/рекомендации.

## 3. Связи и семантика
- [x] Создан `relationships.csv` — 211 связей (192 явных FK + 19 неявных).
- [x] Построены `as-is-erd.mmd` и `implicit-relationships.mmd` (без смежных внутренних систем).
- [x] Проверены FK release-scope, 0 mismatches release_id, 167 unresolved nested refs, 21 unresolved offering, неявные связи chair/role/scope.

## 4. Потоки данных
- [x] `data-flows.md` — 13 публичных потоков: импорт, capture/parse/stage/review/commit, идемпотентность, модерация, стоимость/кампании, конфликты, удаление/восстановление, сравнение, поиск, аналитика, профтест, администрирование, API-чтение.
- [x] `business-rules.md` — правила проверенной системы (BR-REL/ID/ADM/PROV/MOD/CLS/API/UI).
- [x] `dependency-map.md` — публичная карта зависимостей (пакеты, API→таблицы, frontend→API, пишущие пути, триггеры/роли, источники).

## 5. Качество данных
- [x] 39 воспроизводимых SQL на локальной read-only копии (`data-quality/queries.sql`, `results/*.csv`, `diagnostics-summary.md`).
- [x] Реальные результаты: дубли кодов программ, 7 356 vs 10 758 мест, evidence gaps, 560 open, valid_from/to NULL, 28,4% needs_review и др.
- [x] Сверка локального снимка v3 и bundle v5 (`bundle-vs-snapshot.md`).

## 6. Сопоставление с исследованием
- [x] Разобраны 21 класс, 48 гипотез (`stage-07/current.csv`), 87 сценариев (`stage-07/checks7.csv`), retest, stage-10/11 decision; запущен `stage-07/code/verify_results.py` (EXIT=0).
- [x] Созданы `research-mapping.csv` (87), `hypotheses-mapping.csv` (48), `problem-register.csv` (21 публичная проблема).

## 7. Проверка полноты
- [x] Повторный автоматический проход по схеме/CSV/ссылкам/гигиене публикации — `evidence/verification-report.md`, `evidence/publication-preflight.md`.
- [x] Запущены baseline-тесты снимка: Python 181 passed/29 skipped/1 warning; React 180 passed; vanilla 23 passed; bundle validate/dry-run.
- [x] Повторный запуск локальных кластеров подтверждён (`EXIT=0`); неуспешные попытки сохранены в очищенном виде (`evidence/cluster-runs/`, `evidence/harness-failures/`).
- [x] `coverage.md`, `acceptance.md`, `REPRODUCE.md`.

## 8. Публикация
- [x] Сформирован публично допустимый пакет; исключения и причины — `EXCLUDED_MATERIALS.md`.
- [x] Ветка `db-v2/stage-01-audit` создана от актуального `main` (`7b8a6a3`), результаты `stage-01`…`stage-11` не изменялись, добавлена ссылка в корневой `README.md`.
- [x] Выполнены проверки полноты, относительных ссылок, отсутствия секретов/PII/дампов/конфиденциальной информации; ветка отправлена на GitHub без объединения с `main`.
- [ ] Stage 02 — не начат.
