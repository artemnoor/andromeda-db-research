# FINAL_REVIEW — независимое критическое ревью Stage 02

> Дата: 2026-12-15. Объект: `db-v2/stage-02/` на ветке `db-v2/stage-02-domain-model` от `d657348e07eefe6c0432b76430ee47afd743df93`; продукт `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, head `d1f4c7a92b60`). Проверялись исходные артефакты и исполняемые проверки, а не только итоговый отчёт.

## 1. Метод

Выполнены шесть содержательных проходов:

1. **Архитектор предметной области.** Границы, домены, сущности, отношения, альтернативы, сверх-универсализация.
2. **Специалист по образовательным данным.** Термины, организации, программы, приём, планы, классификация; реальные МГТУ/ИТМО/УрФУ.
3. **Системный аналитик.** Полнота уровней, идентичность, время, provenance, состояния, трассировка.
4. **Инженер по целостности данных.** JSON Schema, валидатор, кардинальности, ссылки, инварианты, негативные тесты.
5. **Инженер по качеству.** Позитивные/негативные/property-based тесты, реальные данные, воспроизводимость, границы.
6. **Критик чрезмерной универсализации.** Проверка, не добавлены ли сущности/абстракции без доказанной необходимости; EAV/JSONB/универсальный граф.

Дополнительно запускались независимые субагентские проходы (доменный критик, QA/целостность, образовательный специалист); их выводы сведены с собственными и дали D-16…D-21. Ни один тест не называется PASS, если он не запускался; внешние/недоступные проверки помечены.

## 2. Что проверено фактически

| Проверка | Результат |
|---|---|
| `validate_model.py` | **0 issues**; JSON Schema + 96 сущностей/657 атрибутов/190 связей/50 инвариантов/66 требований/26 свидетельств/54 цикла |
| Позитивные fixtures | BMSTU, ITMO, UrFU, provenance, career, extensibility, governance — **0 issues** |
| Негативные тесты | 13 статических cases + 9 структурных + модельные мутации; ожидаемые коды проверяются, не только exit code |
| Place aggregation | 12 reference cases + property/metamorphic; 7356 vs 10758 на реальном bundle |
| Requirement engine | 15 rule cases: AND/OR/AT_LEAST, alternatives, unknown, waive/add_condition/tie, campaign version |
| Temporal/identity | 4 time questions, retro-correction, merge/unmerge, rename/recode, external ID scope |
| Real data | 940 пулов/2571 связь/7356 сумма/10758 naive; 152 плана/14 165 строк; 53 направления/152 программы/77 кафедр |
| Traceability | 29/29 проблем; 87/87 сценариев (55/29/2/1); 48/48 гипотез (25/13/10); 66 требований; 57 AS-IS |
| Tests | фактический итог — `raw-results/test-summary.json`; при наличии product checkout real-data тест проходит, без него — skipping, не PASS |

## 3. Найденные и устранённые дефекты

| ID | Дефект | Исправление | Регрессия |
|---|---|---|---|
| D-01 | Lifecycle-состояния не совпадали с status-атрибутами | lifecycle-наборы уточнены; отдельные LC | model negative test + full pytest |
| D-02 | REL-* попадали в entities fixtures | dump разделяет entities/relationships | positive fixtures |
| D-03 | value-checker не покрывал duration/list/object/diff | типы/проверки расширены | fixtures/schema |
| D-04 | disputed allocation участвовало в exact-сумме | disputed исключён из accepted, сохранён excluded | AP-08 |
| D-05 | add_condition трактовался как applicability | condition_expression — добавляемое условие | RQ-11/12 |
| D-06 | requirement fixture без rule_set_ref | контекст добавлен | all RQ |
| D-07 | temporal fixture неверно ожидал future known | ожидания исправлены | temporal |
| D-08 | release mixing test не создавал смешение | добавлен release_id другой области | publication |
| D-09 | career fixture без promotion-связи | promotion_ref/REL-146 | career |
| D-10 | AS-IS колонки сдвинуты | field order исправлен | traceability |
| D-11 | Две разные таксономии (16 BMSTU subject-domain и 22 ontology) ошибочно описывались как «версии» | разделены identity/версии; целевой контракт OPEN | taxonomy test |
| D-12 | joint program только synthetic | явно PARTIAL; real не найден | joint test |
| D-13 | counts docs могли быть stale | финальные counts/логи | raw-results |
| D-14 | duplicate reference attribute/relationship могли расходиться | `INV-REF-001` + REF_CONSISTENCY | `test_reference_link_consistency` |
| D-15 | saved/recommendation не могли выразить unknown/legacy версию без фиктивной ссылки | refs optional; active требует; invalid/unknown статусы | unknown saved-result test |
| D-16 | Отсутствовала связь предложение↔пул (2571 реальных links) | ADM-020 + REL-176/177; ASIS-020 исправлен | BMSTU fixture, full pytest |
| D-17 | Epistemic wrappers/ложные truthiness/кардинальности/INV-PUB-001 | нормализация known/unknown, строгие cardinality/interval/code, PUB-001 по active releases | `test_semantic_safety.py`, `test_place_edges.py` |
| D-18 | Реальные fixtures содержали вымышленные/неверные факты (chair, self-study, pool, ITMO/UrFU implementations) | fixtures переписаны по JSONL; source-row test; branch_status | real-data tests |
| D-19 | Профиль/достижения/BVI-квоты/основание/program relations не были связаны | PRG-006/008, ADM-021, achievement node, REL-179…189 | profile/admission/requirements tests |
| D-20 | Нижний приоритет исключения перезаписывал верхний; unknown string false | top tier only; unknown → indeterminate | mixed-priority/unknown tests |
| D-21 | 16/22 таксономии ошибочно названы версиями одной | разделены identity двух таксономий | taxonomy/model tests |

Полный реестр — `defects-and-fixes.csv` (21 дефект).

## 4. Проход 1 — архитектура и предметная область

**Сильные стороны.** 14 доменов покрывают существующие области и границы; ядро/вспомогательные/производные/внешние разделены; 96 сущностей с identity/lifecycle/requirements; 190 связей с кардинальностями/контекстом; альтернативы и 10 ADR фиксируют отказ от универсального parent-child, code-as-ID, EAV/JSONB, places-на-пуле.

**Остаточные вопросы.** 96 сущностей — много для первой реализации; 18 инвариантов conceptual; две таксономии и полная миграция не решены. Критических противоречий между доменами не найдено: разные понятия не слиты, одинаковые названия не используются как ID.

## 5. Проход 2 — образовательные данные

**Проверено:** МГТУ (01.03.02/ИУ9, план/дисциплина/семестры, пул/место, цена), ИТМО (мегафакультет→факультет/институт, два программы 01.03.02, кампусы), УрФУ (институты/филиалы, 879 программ, «Биология» на разных уровнях, новый кампус). Все fixtures — 0 issues.

**Найдено/ограничено:**

- Две таксономии 16/22 — разные таксономии продукта; модель хранит разные identity/версии, но целевой контракт/миграция OPEN. Это не критический дефект модели, но блокирует публикацию классификации как «утверждённой».
- реальное совместное соглашение не найдено; модель/тест синтетические (PARTIAL).
- полные учебные планы/места/стоимость ИТМО/УрФУ не проверены; нельзя заявлять универсальность по этим данным.
- T45 (слепая независимая разметка нового вуза) открыта; ИТМО/УрФУ выбирались автором Stage 02.

## 6. Проход 3 — системный анализ

**Проверено:** цепочки организация→программа→реализация→предложение→пул→место; план→редакция→экземпляр; источник→документ→наблюдение→утверждение→свидетельство→факт; рекомендация→версии; выпуск→активация→публикация.

**Найдено/исправлено:** duplicate reference/relationship (D-14), unknown version (D-15), disputed allocation (D-04), condition semantics (D-05). Остаточные риски: P-04 API/UI; P-21 snapshot; P-26/P-27/P-32; production.

## 7. Проход 4 — целостность данных

- JSON Schema и валидатор проверяют уникальность ID, ссылки, типы, кардинальности, lifecycle, coverage, counts.
- 50 инвариантов: 32 executable, 18 conceptual; conceptual явно не выдаются за проверенные.
- Негативные тесты проверяют именно семантические коды: duplicate instance, missing reference, bad type, missing mandatory, invalid lifecycle, cardinality, duplicate relation, release mixing, invalid money/interval, wrong aggregation, unknown version, ref divergence.
- `REF_CONSISTENCY` добавлен после обнаружения расхождения property vs relationship; positive fixtures подтверждают отсутствие ложных срабатываний.

## 8. Проход 5 — QA/воспроизводимость

- 0 issues модели; полный pytest — см. raw-results; property-based тесты с derandomize/seed; реальный bundle-анализ воспроизводим.
- Без `ANDROMEDA_PRODUCT_ROOT` один real-data тест skipping; это явно не PASS.
- Полные внешние HTML/PDF не публикуются; evidence-register фиксирует URL/дата/хэш/фрагмент.
- Preflight проверяет обязательные артефакты, JSON/CSV, Schema, Mermaid, ссылки, секреты/PII/локальные пути, checksums.

## 9. Проход 6 — критика чрезмерной универсализации

- Нет универсального EAV/JSONB/графа; расширения типизированы.
- Нет обязательных аккаунтов/ПДн; рекомендации/аналитика отделены.
- Перспективные C-возможности не входят в обязательное ядро.
- Не добавлены компетенции/микрокредиты/мероприятия как обязательные сущности; Event — perspective.
- Не выбраны физические таблицы/индексы/очереди/векторный поиск.

## 10. Заключение

**Критических неисправленных дефектов модели не выявлено.** Все найденные в ходе Stage 02 дефекты исправлены и покрыты регрессией (D-01…D-21), кроме явно открытых ограничений: две таксономии 16/22, реальное совместное соглашение, полные планы/места/стоимость ИТМО/УрФУ, T45, 18 conceptual invariants, production/parity. Спорные решения обоснованы в ADR. Модель пригодна для Stage 03 как CONDITIONAL GO, но не является production-приёмкой и не заявляет полную универсальность.

**Почему не GO:** слепая независимая разметка T45 не выполнена; taxonomy-контракт не выбран; полные данные ИТМО/УрФУ не проверены; реальное совместное соглашение не найдено; 18 инвариантов conceptual; production/бэкапы не проверены.

**Почему не NO-GO:** нет подтверждённых критических семантических противоречий; реальные МГТУ/ИТМО/УрФУ представимы; 0 issues модели; 32 инварианта executable; негативные/метаморфные тесты проходят; P-04/P-06/P-09/P-21/P-22 семантически учтены; границы и ограничения прозрачны.
