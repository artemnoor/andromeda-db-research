# Stage 01 — Покрытие аудита

## 1. Источники и степень покрытия

| Источник | Ревизия | Что исследовано | Глубина / ограничения |
| --- | --- | --- | --- |
| `artemnoor/andromeda-db-research` (этапы 1–11) | `main` `7b8a6a3481c65674d7944c58c981c9bf53bad5ea` | README, `stage-02` (21 класс), `stage-03/checks.csv` (87), `stage-07/current.csv` (48), `checks7.csv`, retest/report, `stage-10/decision.md`, `stage-11/README/decision`; запущен `stage-07/code/verify_results.py` (`EXIT=0`, статусы 19/7/22 и 55/29/2/1) | Сводные материалы и реестры; сырые журналы этапов 4–6/8–10 не перепроверялись построчно; результаты `stage-01`…`stage-11` не изменялись |
| Проверенный снимок исходного кода Андромеды | commit `1183cfcdee9e6673824702daddf6d68b12d897a8` (2026-10-27) | 16 миграций, 81 ORM-модель, head-схема `a419d3e81b7c`, ingestion/parser, FastAPI `/api/v1`, React/vanilla frontend, CLI, Directus metadata, тесты, docs | Полный статический аудит + локальный head schema probe; production-БД/бэкапы недоступны; PG16/Directus integration и Playwright не запускались |
| Публичная Андромеда `artemnoor/andromeda` | `main` `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (тег `v1.0.1`, 2026-12-12) | Сверка происхождения: 16/16 миграций совпадают по SHA-256 (LF), добавлена `d1f4c7a92b60`, структура `backend/`+`frontend/`, новые сервисы, отличия данных/снимка профтеста | Только сверка происхождения; аудит публичной версии не проводился (Stage 02 / дельта-проверка) |
| Локальная безопасная read-only копия academic_data_2026_dev | снимок v3, `de41afbb52c8`, 2026-10-05 | 76 таблиц, 662 колонки; 39 SQL-диагностик (read-only), агрегированные результаты; сверка с head/bundle | Не production; часть новых таблиц/колонок отсутствует; сырые метаданные/дампы исключены из публичного пакета |
| Bundle снимка `data/bmstu-2026` | v5, digest `1b44c9ec…`, 22 024 records | `validate` (0 errors/1 warning) и `dry-run` (без БД) | Offline-проверка; production-загрузка не выполнялась |
| Смежные внутренние/legacy-системы | — | В аудите упоминались, но материалы не переносятся в публичный пакет | Исключены (`EXCLUDED_MATERIALS.md`) |

## 2. Покрытие обязательных направлений

| Направление | Статус | Артефакты / объём | Ограничения |
| --- | --- | --- | --- |
| 1. Физическая БД | Выполнено | `schema-inventory.csv` (1887), `schema-columns.csv` (727), `schema-tables.csv` (196), `migrations.csv` (16), `schema-object-counts.json` | Head-схема на одноразовом PG17 (обход проверки PG16 в памяти); сырые дампы/метаданные не публикуются |
| 2. Предметные данные | Выполнено | `entities.csv` (32 сущности проверенной системы) | Проверены все пункты задания: наличие/частичность/отсутствие зафиксированы; legacy-сущности исключены |
| 3. Связи и семантика | Выполнено | `relationships.csv` (211), `as-is-erd.mmd`, `implicit-relationships.mmd` | 192 явных FK + 19 неявных/логических связей |
| 4. Потоки данных | Выполнено | `data-flows.md` (13 потоков), `business-rules.md`, `dependency-map.md` | Живые внешние источники не опрашивались; legacy-потоки исключены |
| 5. Качество данных | Выполнено | `data-quality/queries.sql`, 39 CSV-результатов, `diagnostics-summary.md`, `bundle-vs-snapshot.md` | Реальные проверки на снимке v3; bundle v5 — только validate/dry-run; исключены legacy-агрегаты |
| 6. Сопоставление с исследованием | Выполнено | `research-mapping.csv` (87), `hypotheses-mapping.csv` (48), `problem-register.csv` (21) | 4 проблемы исключены из публичного реестра; статусы гипотез из stage-07/current.csv |
| 7. Проверка полноты | Выполнено в доступном объёме | `evidence/verification-report.md`, `publication-preflight.md`, журналы тестов/кластеров, `PROVENANCE.md` | Production/Directus/PG16/Playwright недоступны; публичная Андромеда `v1.0.1` требует дельта-проверки |

## 3. Фактические проверки

| Проверка | Результат | Где сохранено |
| --- | --- | --- |
| Python baseline | **181 passed, 29 skipped, 1 warning, EXIT=0** | `evidence/pytest-baseline.log`, `test-baseline-meta.txt` |
| React unit tests | **180 passed / 22 files, EXIT=0** | `evidence/vitest-baseline.log`, `vitest-baseline-meta.txt` |
| Vanilla frontend tests | **23 passed, EXIT=0** | `evidence/web-test-baseline.log`, `web-test-baseline-meta.txt` |
| Bundle validate | `valid=true`, 0 errors, 1 warning, 22 024 записи, digest `1b44c9ec…` | `evidence/bundle-validate-current.*` |
| Bundle dry-run | `database_connection_opened=false`, release `bmstu-2026:1b44c9ec…:bundle-v5` | `evidence/bundle-dryrun-current.*` |
| SQL-диагностика | 39 запросов, все выполнены read-only | `data-quality/queries.sql`, `results/`, `diagnostics-summary.md` |
| Head-schema probe | 82 public tables / 727 columns / 575 constraints / 339 indexes / 19 triggers / 7 functions / 4 roles; Alembic check — no new ops | `evidence/schema-object-counts.json`, `orm-vs-db-head*` |
| Повторный запуск кластеров | **EXIT=0**: 55432 `de41afbb52c8`/76; 55435 `a419d3e81b7c`/82; оба остановлены; неуспешные попытки сохранены | `evidence/cluster-runs/` |
| Stage-07 verifier | EXIT=0, статусы 19/7/22 и 55/29/2/1 | `evidence/research-stage07-verify.log` |
| Верификация/префлайт | EXIT=0, 0 ошибок; относительные ссылки, счётчики, секреты/PII/дампы проверены | `evidence/verification-report.md`, `evidence/publication-preflight.md` |
| PG16 integration/Directus/Playwright | **не запускались** (29 skipped / нет окружения) | `evidence/pytest-baseline.log`, `acceptance.md` |

## 4. Исключённые области

Материалы по смежным внутренним/legacy-системам, их БД/данным, полные SQL-дампы и сырые метаданные PostgreSQL, локальные пути/среда, внутренние адреса/инфраструктура и 4 проблемы внутреннего характера исключены из публичного пакета. Перечень и причины — `EXCLUDED_MATERIALS.md`.
