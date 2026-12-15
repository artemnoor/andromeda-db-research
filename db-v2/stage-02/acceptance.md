# Stage 02 — Критерии приёмки и статус

> Статус: **CONDITIONAL GO** как входной пакет для Stage 03; production-готовность и полная универсальность не заявляются. Дата: 2026-12-15. Артефакты: `README.md`, `FINAL_REVIEW.md`, `GO-NO-GO.md`.

| № | Критерий | Статус | Доказательство/ограничение |
|---|---|---|---|
| 1 | Все существенные области существующей Андромеды описаны | **PASS** | 14 доменов: организации, программы, приём, планы, классификация, источники, идентичность, время, профориентация, governance, publication, расширяемость, события; `domain-scope.md`, `domain-model.json` |
| 2 | Существующие данные представимы без необоснованной потери смысла | **PARTIAL** | 57 AS-IS→TO-BE строк; реальные срезы МГТУ/ИТМО/УрФУ; полная построчная миграция не выполнялась; 4 UNRESOLVED/EXTERNAL зоны (classification snapshot, site-editor, analytics, operational metadata) явно помечены |
| 3 | Ключевые понятия однозначно определены | **PASS** | `glossary.md` (G-01…G-49 + внутренние термины), реальные различия (направление/программа/профиль/реализация/предложение; филиал/институт/кампус; план/редакция/дисциплина/экземпляр) |
| 4 | Сущности и объекты-значения разделены | **PASS** | 96 сущностей/понятий; `conceptual_types` (Money, TimeInterval, Workload, …); value-objects не получают сущностный ID |
| 5 | Связи и кардинальности формализованы | **PASS** | 190 связей; `relationships.csv`; 190 проверены валидатором; instance cardinality checks |
| 6 | Бизнес-инварианты описаны и проверяемы | **PASS** | 50 инвариантов; 32 executable (engine/oracles/tests), 18 conceptual; `business-invariants.csv`, `validate_model.py` |
| 7 | Различные области распределения мест корректно представлены | **PASS** | `ADM-008/009/010`; 12 reference cases; real 940/2571/7356/10758; `place_aggregation.py` |
| 8 | Идентичность не зависит только от названия/кода | **PASS** | `ORG-007/008`, `IDN-001/002`; реальные ITMO/UrFU/BMSTU; `identity-model.md`; `INV-IDN-001…003` |
| 9 | Неизвестные значения не смешиваются с нулевыми | **PASS** | 8+ epistemic states; `unknown` vs `0`/`false`; `tests/test_uncertainty.py`, `INV-UNC-001/002` |
| 10 | История и изменения предметно определены | **PASS** | 54 lifecycles; valid/observed/recorded/decided/published; `temporal-semantics.md`; retro-correction/tests |
| 11 | Источники, наблюдения и факты различаются | **PASS** | `PRV-001…012`, `GOV-007`; provenance fixture; `INV-PRV-001…006` |
| 12 | Сохранённые результаты профтеста учитывают версии исходных данных | **PASS** | `CAR-008/009`; release/algorithm/implementation refs; retention/revoke; `INV-CAR-001/002`; P-21/P-26/P-27/P-32 |
| 13 | Все 29 публичных проблем Stage 01 рассмотрены | **PASS** | `problem-traceability.csv` 29/29; DIRECT/PARTIAL/EXTERNAL/NOT_APPLICABLE |
| 14 | Применимые результаты исследования учтены | **PASS** | 87/87 сценариев + 48/48 гипотез, статусы 25/13/10; `research-*`; PASS исследования не выдаётся за PASS модели |
| 15 | Проведена проверка на реальных данных МГТУ | **PASS** | `real_bmstu_slice.json`; полный bundle analysis 940/2571/7356/10758/152/14165; `test_real_data.py` |
| 16 | Предпринята независимая проверка на других университетах | **PASS/PARTIAL** | ИТМО и УрФУ — новые организации, официальные источники 2026-12-15, fixtures 0 issues; реальные соглашения/планы этих вузов не проверены; T45 open |
| 17 | Машинно-читаемая модель валидируется | **PASS** | JSON Schema + `validate_model.py` 0 issues; 96/657/190/50/66/26 counts |
| 18 | Позитивные и негативные тесты выполнены | **PASS** | pytest: **226 passed / 0 failed / 0 skipped** при наличии public product checkout; real-data тест не считается PASS при отсутствии checkout. См. `raw-results/test-summary.json` |
| 19 | Сам валидатор проверен негативными сценариями | **PASS** | `test_model_validation.py` 16 negative mutations; `test_negative_instances.py` 13 static cases; `test_structural_negatives.py` 9 cases; expected codes asserted |
| 20 | Критические дефекты модели устранены | **PASS** | `defects-and-fixes.csv` D-01…D-13; критических не осталось; D-11 taxonomy mismatch/D-12 joint real evidence/D-13 counts — ограничения |
| 21 | Спорные решения обоснованы | **PASS** | `alternatives.md`, 10 ADR; taxonomy версии, identity auto-merge, place aggregation, publication |
| 22 | Исторические и текущие требования различаются | **PASS** | Stage 01 historical snapshot `1183cfc`/v3 `de41afbb52c8` vs current `70d780f`/`d1f4c7a92b60`; evidence fields; P-22/P-21 |
| 23 | Не произошло преждевременного перехода к физической реализации | **PASS** | Нет SQL-таблиц/миграций/индексов/JSONB/очередей/векторного поиска; только концептуальные типы/модель/валидаторы |
| 24 | Подготовлен полный входной пакет для Stage 03 | **PASS/PARTIAL** | README/модель/инварианты/тесты/ADR/трассировка/REPRODUCE; открытые вопросы taxonomy/joint real evidence/T45/curriculum full/Stage 03 physical |

## Критические ограничения

1. **Независимая разметка нового вуза (T45) не выполнена.** ИТМО/УрФУ проверены по официальным страницам, но выбирались автором Stage 02; это не независимая слепая разметка.
2. **Не проверены полные учебные планы/распределения мест/стоимость ИТМО/УрФУ**; проверены структура/каталог/приёмные страницы.
3. **Совместная программа** подтверждена синтетически; реального соглашения в проверенных источниках нет.
4. **Две таксономии (16 BMSTU subject-domain и 22 ontology)** — не версии одной; модель поддерживает разные identity/версии, но выбор целевого контракта/миграция — Stage 03/04.
5. **Production/БД/бэкапы** не проверялись; это не production-приёмка.
6. **P-04** семантика исправлена, но API/UI/агрегатор — Stage 03/05; текущие сырые пулы могут обходить модель.
7. **P-21/P-26/P-27/P-32** требуют физических FK/retention/rate limit/проверки digest — Stage 03.
8. **18 инвариантов conceptual**, не все проверяются движком; это явно указано, не выдаётся за executable.

## Заключение

Stage 02 пригоден как входной пакет Stage 03 при условиях `GO-NO-GO.md`. Оценка не максимальная; главные снижения — отсутствие слепой независимой разметки T45, неполная проверка планов/мест ИТМО/УрФУ, реальное совместное соглашение, taxonomy mismatch и production-неизвестность.
