# Stage 02.1 — Приёмка и критерии допуска к Stage 03

> Ветка `db-v2/stage-02-domain-model`; база Stage 01 `d657348e07eefe6c0432b76430ee47afd743df93`; продукт `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`. Дата: 2026-12-15. **Решение: CONDITIONAL GO.**

## 1. Обязательные условия §27

| № | Условие | Статус | Доказательство |
|---:|---|---|---|
| 1 | Семантика общего конкурса и индивидуального распределения разделена | **PASS** | `seat_semantics`/`query_kind`; AP-01/01b; `test_external_review_defect_a_shared_pool_is_not_dedicated` |
| 2 | Точные агрегаты не формируются при недостаточных доказательствах | **PASS** | отсутствие отношения ≠ disjoint; bounds/abstain; AP-02b/05/14/18/24; finite-set oracle |
| 3 | Эталонный агрегатор и семантический валидатор согласованы | **PASS** | `_check_aggregates_common_oracle` → `aggregate_places`; `test_aggregate_validator.py`; M02/M04/M05/M06/M08/M09/M10 killed |
| 4 | Равенство, пересечения, подмножества корректно учитываются | **PASS** | AP-02/05/11/13/14/15/16/22; `test_place_edges.py`; M05/M06/M08 |
| 5 | Повторяющиеся ID с несовместимым содержанием обнаруживаются | **PASS** | canonical payload; AP-17; `test_external_review_defect_c2...`; M01 |
| 6 | Независимые распределения не объединяются ошибочно | **PASS** | AP-18; C1 test; M04 killed |
| 7 | Противоречивые источники не разрешаются порядком входа | **PASS** | C4 test permutations; property metamorphic; M08 |
| 8 | Разные кампании не смешиваются | **PASS** | AP-19; `test_property_campaigns_never_mixed`; M09 |
| 9 | Неизвестность не превращается в ноль | **PASS** | AP-09/20; `test_unknown_is_not_zero`; `test_unknown_not_zero_in_aggregate`; M03 |
| 10 | Время действия и время знания разделены | **PASS** | D1 test; `known_at` strict; M11 killed |
| 11 | Комбинированные бивременные запросы проверены | **PASS** | D2 test 500k/520k; `bitemporal_value_at` |
| 12 | Исторический контекст сохраняется | **PASS** | D3 status_history; `retro_correct`; M12 killed |
| 13 | Независимые исключения корректно компонуются | **PASS** | RQ-13, waive+add_condition, replace/lower different nodes; M07/M13 |
| 14 | Истёкшие и неприменимые исключения не используются | **PASS** | expired/future/other rule-set/category tests; M14 |
| 15 | Критические операции идентичности проверены | **PASS** | merge/unmerge/split validation, target edits, relations, candidate evidence+decision, dedupe; M15/M16 |
| 16 | Минимальная достаточность модели обоснована | **PASS** | `entity-justification.csv` (96); `model-complexity-review.md`; A/B; 0 redundant |
| 17 | Все существенные исходные данные сопоставлены с моделью | **PASS** | 57 AS-IS→TO-BE; 29 problems; `REL-...` заменено; traceability tests |
| 18 | Все инварианты имеют определённый статус проверяемости | **PASS** | `invariant-coverage.csv` (50): 32 executable + 18 conceptual/partial с классификацией |
| 19 | Тесты обнаруживают ключевые намеренные дефекты | **PASS** | mutation testing **16/16 killed** (`raw-results/mutation-testing/summary.json`) |
| 20 | Проверка реальных университетов расширена в доступном объёме | **PARTIAL** | МГТУ полный bundle/940/2571; ИТМО AI360+план; УрФУ PDF плана; но T45/joint/полные стоимость/места/все строки не закрыты |
| 21 | Ограничения универсальности явно задокументированы | **PASS** | `university-validation.md`, `t45-limited-validation.md`, `OPEN_QUESTIONS.md`, `GO-NO-GO.md` |
| 22 | Документация и машинно-читаемые определения согласованы | **PASS** | counts 96/671/190/50/66/31/54; model/JS/CSV/schema tests; preflight; `semantic-contract.md`; Stage 03 terminology fixed |
| 23 | Не произошло преждевременного перехода к физической реализации | **PASS** | нет SQL/миграций/backend/admin product/JSONB/индексов/очередей; Stage 03 = логическая архитектура |
| 24 | Подготовлен полный входной пакет для Stage 03 | **PASS (с ограничениями)** | все обязательные артефакты, traceability, ADR, тесты, raw-results; ограничения §2 |

## 2. Что не выполнено/ограничения (не критические семантические дефекты)

- **T45** независимая слепая разметка нового вуза — OPEN; ТГУ проверен ограниченно и автором (EV-031), см. `t45-limited-validation.md`.
- **Таксономии 16/22** — открытый вопрос (Q-015); миграция 14 915/4 240 не выполняется.
- **ИТМО/УрФУ** — не разобраны полностью все строки/кредиты/формы контроля/стоимость/распределение мест; реальное совместное соглашение не найдено (Q-016/Q-017).
- **18 conceptual/partial инвариантов** — требуют Stage 03/04/человеческого/внешнего решения.
- **Production/parity/backup/Directus/Playwright** — не проверялись (BLOCKED, не PASS).
- **P-04/P-21/P-26/P-27/P-32** — закрываются на уровне реализации/API/UI; модель даёт семантику и reference.

## 3. Критерии приёмки (фактические результаты)

| Критерий | Факт |
|---|---|
| Модель/схема | `validate_model.py` — 0 issues; JSON Schema Draft 2020-12 — valid |
| Размер | 14 доменов, 96 сущностей, 671 атрибут, 190 связей, 50 инвариантов, 66 требований, 31 свидетельство, 54 жизненных цикла |
| Тесты | **311 passed, 0 failed, 0 skipped** с `ANDROMEDA_PRODUCT_ROOT` и `ANDROMEDA_UNIVERSITY_DOCS`; без них real/source tests skip (не PASS) |
| Мутации | 16/16 killed |
| Реальный МГТУ | 940 пулов/2571 связей конвертированы; 890 per-pool exact, 50 indeterminate; 127 offerings indeterminate; all-pools indeterminate lower=173; 7356 не общая вместимость |
| Реальные ИТМО/УрФУ | fixtures 0 issues; source-check по sha256/строкам при наличии документов; ограничения зафиксированы |
| Трассировка | 29/29 проблем, 87/87 сценариев (55/29/2/1), 48/48 гипотез (25/13/10), 66/66 требований, 57 AS-IS→TO-BE |
| Контроль публикации | preflight — 0 issues; checksums — 0 errors; нет секретов/ПДн/сырых бинарников |

## 4. Решение приёмки

Stage 02.1 **принят условно (CONDITIONAL GO)** как входной пакет для Stage 03. Отсутствие подтверждённых критических семантических противоречий и 16/16 убитых мутаций позволяют перейти к логической архитектуре (Stage 03) с условиями из `GO-NO-GO.md` §3. Физическая реализация/миграции — только Stage 05; Stage 03 не начат.
