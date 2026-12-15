# Stage 02.1 — Воспроизведение

## 1. Требования

- Python 3.11 (проверено на 3.11.9).
- `pytest` 8.x, `jsonschema` 4.x, `hypothesis` 6.x; для source-check локально: `openpyxl`, `PyMuPDF` (`fitz`). Backend/PostgreSQL/Browser не требуются.
- Публичный checkout `artemnoor/andromeda` @ `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`) — только для real-data тестов/анализа bundle; production не используется.
- Для расширенной проверки ИТМО/УрФУ — локально скачанные официальные документы (не коммитятся):
  - `itmo_ai360_plan.xlsx` (sha256 `1fd89e716670c319ddbf9473c2236588dbba7d0b03bedf4113b67d9befc52bad`, URL из EV-028);
  - `urfu_biology_plan_00113713.pdf` (sha256 `e105426f8c9591c6c099937186b904714fc6477d1792cd4e7329bbacb206ffe7`, URL из EV-029).
  Без них source-check тесты skip (не PASS).

## 2. Сборка и проверка модели

```powershell
cd db-v2/stage-02
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'

python validation/build_model.py
# domains 14, entities 96, attributes 671, relationships 190,
# invariants 50, requirements 66, evidence 31, lifecycles 54

python validation/validate_model.py          # issues: 0
python validation/validate_model.py --json   # raw-results/model-validation.json
```

`build_model.py` собирает `domain-model.json`, CSV и `conceptual-erd.mmd` из `validation/model_data.py`, `model_relations.py`, `model_registry.py`; JSON Schema проверяет структуру.

## 3. Фикстуры и тесты

```powershell
python fixtures/build_fixtures.py
python fixtures/build_places_fixture.py
$env:ANDROMEDA_PRODUCT_ROOT='<public andromeda checkout @70d780f>'
$env:ANDROMEDA_UNIVERSITY_DOCS='<folder with itmo_ai360_plan.xlsx + urfu_biology_plan_00113713.pdf>'
python -m pytest tests -q --junitxml=raw-results/pytest.xml
# с product + university docs: 334 passed, 0 failed, 0 skipped
```

Без `ANDROMEDA_PRODUCT_ROOT` real-data тесты skip; без `ANDROMEDA_UNIVERSITY_DOCS` source-check skip — это не PASS. В `raw-results/test-summary.json` фиксируются фактические counts/время/пакеты.

Отдельные группы:

```powershell
python -m pytest tests/test_place_aggregation.py tests/test_place_edges.py tests/test_edge_cases_02_1.py tests/test_aggregate_validator.py -q
python -m pytest tests/test_property_metamorphic.py -q
python -m pytest tests/test_requirements.py -q
python -m pytest tests/test_temporal_identity.py -q
python -m pytest tests/test_real_data.py tests/test_real_university_sources.py -q
```

Property-based использует Hypothesis `derandomize=True` и фиксированный seed; конечный множественный оракул независим от `place_aggregation`.

## 4. Анализ реального bundle (read-only)

```powershell
$env:ANDROMEDA_PRODUCT_ROOT='<public andromeda checkout @70d780f>'
python validation/analyze_real_bundle.py
```

Ожидаемо: 940 пулов, 2571 связь, 890 per-pool exact, 50 indeterminate, 32 zero exact, сумма вместимостей 7356, наивное соединение 10758 (невалидно), 127 offerings indeterminate, all-pools indeterminate lower=173, 152 плана/14165 строк. Результат — `raw-results/bmstu-bundle-analysis.json`.

## 5. Аудит, мутации, preflight

```powershell
python validation/build_counterexamples.py
python validation/mutation_testing.py          # 20/20 killed (M01–M20); raw-results/mutation-testing/
python validation/build_audits.py              # entity-justification/invariant-coverage/test-coverage из JUnit
python validation/checksums.py --write
python validation/preflight.py                 # JSON/CSV/schema/Mermaid/links/secrets/local paths/checksums
python validation/checksums.py --verify
```

`preflight.py` проверяет обязательные артефакты, JSON/CSV, JSON Schema/валидатор модели, Mermaid, ссылки, секреты/PII/локальные пути, бинарники и контрольные суммы; результат — `raw-results/preflight.json`. `.env`, пароли, токены, сырые PDF/XLSX/HTML, production-данные не коммитятся. `ANDROMEDA_PRODUCT_ROOT`/`ANDROMEDA_UNIVERSITY_DOCS` — только локальные параметры запуска.

## 6. Свидетельства и ограничения

- `evidence-register.csv` — 31 свидетельство: официальные URL/дата/sha256/фрагмент и product/Stage 01 артефакты. Для веб-страниц sha256 может быть пустым, если страница динамическая; фиксируются URL/дата/фрагмент. Для скачанных документов sha256 обязателен (EV-028, EV-029).
- Сырые документы не публикуются; source-check подтверждает соответствие fixture исходному документу при наличии локальной копии.
- Production/БД/бэкапы/Directus/Playwright/DAM/PDF не проверялись в Stage 02.1; это Stage 03–05/отдельный доступ.
- Stage 03 — логическая архитектура, Stage 04 — экспериментальная проверка, Stage 05 — физическая реализация/миграция; Stage 03 не начат.
