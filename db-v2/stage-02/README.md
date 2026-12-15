# Stage 02.1 — Концептуальная предметная модель Андромеды DB 2.0

> Ветка: `db-v2/stage-02-domain-model`. База: Stage 01 `d657348e07eefe6c0432b76430ee47afd743df93`. Продукт: `artemnoor/andromeda` `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, schema head `d1f4c7a92b60`). Дата: 2026-12-15. **Stage 03 не начат; Stage 03 — логическая архитектура, Stage 04 — экспериментальная проверка, Stage 05 — физическая реализация и миграция.**

## 1. Что это

Концептуальная предметная модель домена Андромеды: организации/структура, образовательные программы, приём и распределение мест, учебные планы/содержание, классификация, происхождение/доказательства/факты, идентичность, время, неизвестность, профориентация/рекомендации/продвижение, редакционный контур/аналитика, публикация, расширяемость. Stage 02.1 — финальная семантическая полировка после внешнего ревью `81cad56` (устранены критические дефекты A–E и дополнительные дефекты D-22…D-37); точечная коррекция после `2590258` закрыла D-38…D-40 (неполное покрытие целей, обязательный `query_kind`, полный контекст).

Модель не является SQL-схемой, миграцией, ERD для PostgreSQL или выбором JSONB/очередей/векторного поиска. Логическая/физическая архитектура — Stage 03–05.

**Ключевые результаты:**

- 14 доменов; **96 сущностей/понятий**; **671 атрибут**; **190 связей**; **50 бизнес-инвариантов** (32 executable + 18 conceptual/partial); **66 требований**; **31 свидетельство**; **54 жизненных цикла**.
- `domain-model.json` + JSON Schema; валидатор модели; исполняемый семантический валидатор; **единый** эталонный агрегатор мест (`seat-aggregation-v2`); движок требований/исключений; темпоральный/identity reference; полный анализ реального bundle МГТУ.
- **334** тестовых случая (positive/negative/property/metamorphic/real-source/real-university/source-check), **0 failed/0 skipped** при наличии публичного продукта и локальных официальных документов; без них source/real tests skip (не PASS). См. `raw-results/test-summary.json`, `test-coverage.csv`.
- **Mutation testing 20/20 killed** (`raw-results/mutation-testing/`, M01–M20).
- Реальные данные: МГТУ (940 пулов/2571 связь полностью преобразованы; 890 exact/50 indeterminate; 7356 — только сумма вместимостей, не доказанная общая вместимость; all-pools/offerings indeterminate), ИТМО (структура, 26 программ, 2 программы 01.03.02, карточка AI360, официальная таблица плана на 8 семестров), УрФУ (институты/филиалы/уровни, официальный PDF плана №9285 v1, нагрузка/блоки).
- T45: выполнена только ограниченная авторская проверка ТГУ (EV-031); **T45 остаётся OPEN**.
- Трассировка: **29/29** публичных проблем Stage 01, **87/87** сценариев (55/29/2/1), **48/48** гипотез (25/13/10), **66/66** требований, **57** AS-IS→TO-BE.
- Решение: **CONDITIONAL GO** (см. `GO-NO-GO.md`, `FINAL_REVIEW.md`, `acceptance.md`); Stage 03 не начат.

## 2. Карта артефактов

### 2.1. Границы, словарь, модель

| Файл | Назначение |
|---|---|
| `semantic-contract.md` | единая карта авторитетных контрактов/эталонов |
| `domain-scope.md` | категории A/B/C, ядро/вспомогательные/производные/внешние, собственность |
| `domain-boundaries.md` | что входит/не входит, внешние системы, пользовательский/редакционный контуры |
| `glossary.md` | глоссарий, синонимы, различные значения |
| `domain-model.md` | обзор модели, сущности/связи/принципы |
| `domain-model.json` | нормативная machine-readable модель |
| `domain-model.schema.json` | JSON Schema (draft 2020-12) |
| `entities.csv` / `attributes.csv` / `relationships.csv` | 96 сущностей / 671 атрибут / 190 связей |
| `business-invariants.csv` | 50 инвариантов (формулировка/исключения/проверка) |
| `invariant-coverage.csv` | аудит всех 50 инвариантов: механизм, тесты, ограничения |
| `entity-justification.csv` | аудит минимальной достаточности всех 96 сущностей |
| `conceptual-erd.mmd` | концептуальная Mermaid ERD (не физическая) |
| `lifecycle-model.md`, `identity-model.md`, `temporal-semantics.md` | жизненные циклы, идентичность, время |
| `admission-model.md` | приём, семантика мест, отношения, требования/исключения |
| `curriculum-model.md` | планы/редакции/профили/дисциплины/классификация |
| `provenance-semantics.md`, `uncertainty-model.md` | происхождение/доказательства, unknown vs 0/false |
| `extensibility-model.md` | расширяемость и справочники |

### 2.2. Проверка, тесты, аудит

| Файл | Назначение |
|---|---|
| `validation/build_model.py` | сборка JSON/CSV/ERD из исходных определений |
| `validation/validate_model.py` | структурная/семантическая проверка модели |
| `validation/semantic_engine.py` | валидатор экземпляров; сохранённые `ADM-010` проверяются единым агрегатором |
| `validation/place_aggregation.py` | эталонный агрегатор мест (`seat-aggregation-v2`) |
| `validation/requirement_engine.py` | AND/OR/AT_LEAST, композиция исключений, трёхзначная логика |
| `validation/temporal_identity.py` | bitemporal/known_at/published_at/retro_correct; identity/dedupe |
| `validation/analyze_real_bundle.py` | read-only полный анализ 940 пулов/2571 связей и bundle |
| `validation/mutation_testing.py` | 20 целенаправленных мутаций на изолированных копиях |
| `validation/build_audits.py` | генерация entity-justification/invariant-coverage/test-coverage |
| `fixtures/` | реальные срезы МГТУ/ИТМО/УрФУ + формальные/негативные фикстуры |
| `tests/` | 334 тестовых случая (см. `test-coverage.csv`) |
| `raw-results/` | фактические логи/JSON, JUnit, mutation-testing, preflight |
| `evidence-register.csv` | 31 свидетельство: URL/файл/дата/хэш/фрагмент/назначение |
| `REPRODUCE.md` | воспроизведение команд/окружения |

### 2.3. Трассировка, ревью и решение

| Файл | Назначение |
|---|---|
| `as-is-to-to-be.csv` | 57 сопоставлений AS-IS→TO-BE |
| `problem-traceability.csv` | все 29 публичных проблем Stage 01 |
| `requirements-traceability.csv` | 66 требований A/B/C → сущности/инварианты/тесты |
| `research-scenario-mapping.csv` | 87 сценариев (статусы 55/29/2/1) |
| `research-hypotheses-mapping.csv` | 48 гипотез (25/13/10) |
| `university-validation.md` | МГТУ/ИТМО/УрФУ, реальные источники/ограничения |
| `t45-limited-validation.md` | ограниченная авторская проверка ТГУ; T45 OPEN |
| `alternatives.md`, `ADR/` | альтернативы и 12 ADR (включая ADR-011/012) |
| `counterexamples.csv` | 29 контрпримеров (initial→expected→original→resolution→test) |
| `defects-and-fixes.csv` | D-01…D-40 |
| `independent-review-response.md` | ответ на внешнее ревью |
| `model-complexity-review.md` | сравнение A/B, минимальная достаточность |
| `FINAL_REVIEW.md`, `acceptance.md`, `GO-NO-GO.md` | финальное ревью, приёмка, решение |
| `PROGRESS.md` | журнал выполнения |

## 3. Проверка (кратко)

```powershell
cd db-v2/stage-02
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
python validation/build_model.py
python validation/validate_model.py          # issues: 0
python fixtures/build_fixtures.py
python fixtures/build_places_fixture.py
$env:ANDROMEDA_PRODUCT_ROOT='<public andromeda checkout @70d780f>'
$env:ANDROMEDA_UNIVERSITY_DOCS='<folder with itmo_ai360_plan.xlsx, urfu_biology_plan_00113713.pdf>'
python -m pytest tests -q                   # 334 passed (with sources; otherwise some skip)
python validation/analyze_real_bundle.py     # 940/2571/890 exact/50 indeterminate
python validation/mutation_testing.py        # 20/20 killed
python validation/preflight.py
```

`ANDROMEDA_PRODUCT_ROOT` и `ANDROMEDA_UNIVERSITY_DOCS` не коммитятся; без них real-data/source-check тесты skip и не считаются PASS. Сырые PDF/XLSX/HTML не публикуются — только URL/хэши/фрагменты.

## 4. Что остаётся за рамками / ограничения

- Stage 03–05: логическая архитектура, физическая схема/миграции/JSONB/индексы/очереди/RLS/retention; production-БД/бэкапы/Directus/Playwright; продукт не изменялся.
- T45 независимая слепая разметка — OPEN; ИТМО/УрФУ расширены, но полные планы/места/стоимость/все строки не разобраны; реальное совместное соглашение не найдено.
- Две таксономии 16/22 — открытый вопрос; 18 conceptual/partial инвариантов требуют Stage 03/04/внешнего решения; 7356 не является доказанной общей вместимостью приёма.
- Открытые вопросы T45, таксономий 16/22 и неполного покрытия университетов **не закрыты** и перенесены в требования последующих этапов (`GO-NO-GO.md` §3, `OPEN_QUESTIONS.md`).
