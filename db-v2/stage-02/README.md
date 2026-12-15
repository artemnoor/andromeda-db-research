# Stage 02 — Концептуальная предметная модель Андромеды DB 2.0

> Ветка: `db-v2/stage-02-domain-model`. База: Stage 01 `d657348e07eefe6c0432b76430ee47afd743df93`. Продукт: `artemnoor/andromeda` `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, schema head `d1f4c7a92b60`). Дата: 2026-12-15. Stage 03 не начат.

## 1. Что это

Фундаментальная концептуальная модель предметной области Андромеды: организации/структура, образовательные программы, приём и распределения мест, учебные планы/содержание, классификация, источники/доказательства/факты, идентичность, время, неизвестность, профориентация/рекомендации/продвижение, редакционный контур/аналитика, выпуски/публикация, расширяемость.

Модель не является SQL-схемой, миграцией, ERD для PostgreSQL или выбором JSONB/очередей/векторного поиска. Физическая архитектура — Stage 03+.

**Ключевые результаты:**

- 14 доменов; **96 сущностей/понятий**; **657 атрибутов**; **190 связей**; **50 бизнес-инвариантов**; **66 требований**; **26 свидетельств**; **54 жизненных цикла**.
- `domain-model.json` + JSON Schema; валидатор модели; исполняемый семантический движок; эталон агрегации мест; движок требований; темпоральные/идентичностные проверки.
- **226** тестовых проверок (позитивные/негативные/метаморфные/property-based), негативные тесты валидатора; `raw-results/test-summary.json`.
- Проверка на **МГТУ** (контроль), **ИТМО** и **УрФУ** (дополнительные организации, официальные источники 2026-12-15).
- Трассировка **29 публичных проблем**, **87 сценариев**, **48 гипотез**, **57 AS-IS→TO-BE**.
- Решение: **CONDITIONAL GO** (см. `GO-NO-GO.md`); Stage 03 не начат.

## 2. Карта артефактов

### 2.1. Границы, словарь, модель

| Файл | Назначение |
|---|---|
| `domain-scope.md` | категории A/B/C, ядро/вспомогательные/производные/внешние, собственность organizations |
| `domain-boundaries.md` | что входит/не входит, внешние системы, пользовательские/редакционные границы |
| `glossary.md` | контролируемый словарь, неоднозначности, внутренние термины Андромеды |
| `domain-model.md` | обзор модели, сущности/слои/принципы, как читать |
| `domain-model.json` | нормативная машинно-читаемая модель |
| `domain-model.schema.json` | JSON Schema (draft 2020-12) |
| `entities.csv` | 96 сущностей: домен, вид, идентичность, свойства, инварианты, требования, свидетельства |
| `attributes.csv` | 657 свойств: тип, кардинальность, допустимые значения, unknown, время, проверки |
| `relationships.csv` | 190 связей: кардинальности, опциональность, контекст, период, примеры/контрпримеры |
| `business-invariants.csv` | 50 инвариантов: формально/основание/исключения/допустимые/запрещённые/проверка |
| `conceptual-erd.mmd` | обзорная ERD (Mermaid; не физическая) |
| `lifecycle-model.md` | жизненные циклы/переходы |
| `identity-model.md` | идентичность, внешние ID, merge/split/unmerge |
| `temporal-semantics.md` | 4 временных вопроса и сценарии |
| `admission-model.md` | приём, пулы, места, агрегация, требования, стоимость |
| `curriculum-model.md` | планы/редакции/дисциплины/экземпляры/классификация |
| `provenance-semantics.md` | источники/документы/свидетельства/факты |
| `uncertainty-model.md` | unknown/not_stated/not_applicable/... vs 0/false |
| `extensibility-model.md` | 10 сценариев расширяемости и реестр |

### 2.2. Проверка, тесты, происхождение

| Путь | Назначение |
|---|---|
| `validation/build_model.py` | сборка JSON/CSV/ERD из исходных определений |
| `validation/validate_model.py` | структурная/семантическая валидация модели (issues/exit code) |
| `validation/semantic_engine.py` | валидатор экземпляров: свойства, типы, ссылки, кардинальности, статусы, инварианты |
| `validation/place_aggregation.py` | независимый эталон агрегации мест |
| `validation/requirement_engine.py` | AND/OR/AT_LEAST, минимумы, исключения, tie |
| `validation/temporal_identity.py` | value_at/known_at/published_at/history, identity changes |
| `validation/analyze_real_bundle.py` | read-only анализ реального bundle МГТУ |
| `validation/build_mappings.py` | problem/AS-IS/research mappings |
| `fixtures/` | реальные срезы МГТУ/ИТМО/УрФУ + синтетические случаи + негативные кейсы |
| `tests/` | pytest: модель, экземпляры, места, требования, время/идентичность, provenance, career, extensibility, governance/publication, uncertainty, real data, traceability, property/metamorphic |
| `raw-results/` | фактические логи/JSON тестов и анализа bundle |
| `evidence-register.csv` | 26 свидетельств: URL/файл/дата/хэш/фрагмент/назначение |
| `REPRODUCE.md` | воспроизведение команд/окружения |

### 2.3. Трассировка и решения

| Файл | Назначение |
|---|---|
| `as-is-to-to-be.csv` | 57 сопоставлений AS-IS→TO-BE (PRESERVE/RENAME/SPLIT/TRANSFORM/DERIVE/EXTERNAL) |
| `problem-traceability.csv` | все 29 публичных проблем Stage 01 |
| `requirements-traceability.csv` | 66 требований A/B/C → сущности/инварианты/тесты |
| `research-scenario-mapping.csv` | 87 сценариев исследования (статусы 55/29/2/1 сохранены, не PASS модели) |
| `research-hypotheses-mapping.csv` | 48 гипотез (25/13/10) |
| `alternatives.md` | альтернативы и обоснование |
| `ADR/` | 10 ADR с отвергнутыми вариантами |
| `university-validation.md` | МГТУ/ИТМО/УрФУ, реальные источники/ограничения |
| `defects-and-fixes.csv` | найденные дефекты/исправления/регрессии |
| `FINAL_REVIEW.md` | независимое критическое ревью и остаточные ограничения |
| `acceptance.md` | критерии приёмки Stage 02 |
| `GO-NO-GO.md` | оценка/решение |
| `PROGRESS.md` | журнал выполнения |

## 3. Проверка

```powershell
cd db-v2/stage-02
$env:PYTHONUTF8='1'
python validation/build_model.py
python validation/validate_model.py
python fixtures/build_fixtures.py
$env:ANDROMEDA_PRODUCT_ROOT='<public andromeda checkout @70d780f>'
python -m pytest tests -q
python validation/analyze_real_bundle.py
```

Ожидаемо: `validate_model.py` → `issues: 0`; `pytest` → все тесты passed (при наличии product checkout; без него real-data тесты skipping, но это не PASS и отмечено); `analyze_real_bundle.py` → 940/2571/7356/10758. Подробности/логи — `REPRODUCE.md`, `raw-results/`.

## 4. Что не входит

Физические таблицы/индексы/JSONB/очереди/векторный поиск/RBAC/RLS; production-БД/бэкапы; изменение backend/админки/БД; персональные данные; независимая разметка T45; полные учебные планы ИТМО/УрФУ; реальные совместные соглашения. Stage 03 не начат.
