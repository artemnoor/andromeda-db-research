# Stage 01 — AS-IS Architecture Audit

**Итог:** аудит выполнен в доступном безопасном объёме и опубликован для независимой проверки. Полная production-приёмка не заявляется: production-БД, бэкапы, Directus runtime, PG16 integration и Playwright e2e не проверялись.

## Происхождение и объём

- **Проверенный снимок исходного кода Андромеды:** commit `1183cfcdee9e6673824702daddf6d68b12d897a8` (2026-10-27), 16 Alembic-миграций, head `a419d3e81b7c`, 81 ORM-модель, 82 public-таблицы.
- **Актуальная публичная версия для сверки:** `artemnoor/andromeda`, `main` `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (тег `v1.0.1`, 2026-12-12). Установлено, что все 16 проверенных миграций совпадают, добавлена миграция `d1f4c7a92b60_add_prof_test_saved_results`, изменена структура репозитория и данные; аудит на новую миграцию/изменения не распространяется. Детали — [PROVENANCE.md](PROVENANCE.md).
- **Исследование-основание:** `artemnoor/andromeda-db-research`, `main` `7b8a6a3481c65674d7944c58c981c9bf53bad5ea`: 21 класс, 48 гипотез, 87 сценариев, решение stage-11.

## Что исследовано и как

- Статический аудит кода снимка: 16 миграций, 81 ORM-модель, репозитории, ingestion/парсеры, FastAPI `/api/v1` (27 GET-путей, 46 схем), React и vanilla frontend, CLI, Directus metadata, тесты, документация.
- Фактическая схема head `a419d3e81b7c`: одноразовый локальный кластер PostgreSQL 17.4 (с диагностическим обходом проверки PG16 в памяти, исходники не менялись) → `information_schema`/`pg_catalog`: 4 схемы, 82 public-таблицы, 727 колонок, 575 ограничений (82 PK, 192 FK, 185 UNIQUE, 115 CHECK, 1 EXCLUDE), 339 индексов, 19 триггеров, 7 custom-функций, 4 технические роли, 57 `academic_read` views, 57 `directus_read` таблиц.
- Безопасный локальный read-only снимок academic_data_2026_dev (ревизия `de41afbb52c8`, bundle v3, 2026-10-05): 76 таблиц, 662 колонки; выполнены 39 воспроизводимых SQL-диагностик (`data-quality/queries.sql`, `results/`, `diagnostics-summary.md`).
- Текущий bundle снимка: `bundle validate` — 0 ошибок, 1 warning, 22 024 записи; `bundle import --dry-run` — без подключения к БД.
- Проверка исследования: `stage-07/code/verify_results.py` — `EXIT=0` (статусы 19/7/22 по гипотезам и 55/29/2/1 по сценариям).
- Baseline-тесты снимка (без изменений кода): Python **181 passed, 29 skipped, 1 warning**; React **180 passed** (22 файла); vanilla **23 passed**. PG16 integration, Directus runtime и Playwright e2e не запускались.

## Ключевые количественные результаты

| Область | Значение |
| --- | --- |
| Схема head `a419d3e81b7c` | 4 схемы; 82 таблицы; 727 колонок; 575 ограничений; 339 индексов; 19 триггеров; 7 функций; 4 роли; 16 миграций; 57+57 проекций |
| ORM ↔ head DB | Полное совпадение 81 таблицы/колонок/nullable/PK; вне ORM — `academic_data_alembic_version`; Alembic `check` — no new operations |
| Локальный снимок vs head | 163 отличия (6 таблиц, 65 колонок, views/read-model/роли и др.) |
| Логические сущности / связи | 32 сущности (`entities.csv`), 211 связей: 192 явных FK + 19 неявных (`relationships.csv`) |
| Публичные проблемы | 21 (`problem-register.csv`: P-01, P-03…P-11, P-13…P-22, P-25); 4 исключены из публичного пакета |
| Сопоставление с исследованием | 87 сценариев (`research-mapping.csv`), 48 гипотез (`hypotheses-mapping.csv`); статусы по 87: частично 59, не соответствует 11, не проверено 10, не применимо 7 |

## Подтверждённые ключевые проблемы (публичная редакция)

Полный реестр — [problem-register.csv](problem-register.csv). Критические (P0):
- **P-01** неполная защита неизменяемости committed-выпусков: триггер установлен только на 7 таблицах; остальные release-scoped таблицы не защищены от UPDATE/DELETE на уровне БД;
- **P-04** риск двойного учёта мест: сумма `places` по пулам 7 356, через M:N связи — 10 758 (+46%); 450 пулов связаны >1 предложением; 50 пулов с NULL places; 80 открытых конфликтов квот; `place_quota_assertions` пуста;
- **P-05** пробелы provenance: в снимке v3 evidence-связи покрывают 8 898/14 165 строк плана и 836/940 пулов; `quoted_fragment=NULL` у всех 13 886 свидетельств; 560 открытых manual review;
- **P-06** дубли кодов программ: `12.03.04` — 11 разных профилей; unique-ограничение снято;
- **P-07** неразрешённые ссылки и неоднозначные кафедры: 21/127 предложений без программы, 167 unresolved refs, `relation_type=NULL` у всех 152 связей program↔department;
- **P-09** неполная темпоральность: `valid_from/valid_to` NULL во всех 340 тарифах, 940 пулах, 311 текущих и 783 исторических статистиках; 12 таблиц ядра без temporal-полей.

Высокие (P1) и умеренные (P2): P-03, P-08, P-10, P-11, P-13…P-22, P-25 — см. реестр.

## Проверка публичной поставки

- [EXCLUDED_MATERIALS.md](EXCLUDED_MATERIALS.md) — перечень исключённых материалов и причин.
- [REPRODUCE.md](REPRODUCE.md) — инструкция по воспроизведению проверок.
- [acceptance.md](acceptance.md), [coverage.md](coverage.md), [PROGRESS.md](PROGRESS.md).
- `evidence/verification-report.md` и `evidence/publication-preflight.md` — результаты проверки целостности, ссылок и гигиены публикации.
- Журналы запусков: `evidence/cluster-runs/` (неуспешные попытки и успешный повторный запуск), `evidence/harness-failures/`, `evidence/*-baseline.log`, `evidence/bundle-*`, `evidence/research-stage07-verify.log`.

## Ограничения

- Production-БД, бэкапы, Directus runtime, PG16 integration, Playwright e2e и live-источники не проверялись.
- Проверенный снимок — `1183cfc` (head `a419d3e81b7c`); публичная Андромеда `v1.0.1` новее (добавлена миграция `d1f4c7a92b60`, изменены структура и данные) — требуется дельта-проверка перед Stage 02.
- Из публичного пакета исключены материалы смежных внутренних/legacy-систем, сырые метаданные/дампы схемы, локальные пути и детали внутренней инфраструктуры.
