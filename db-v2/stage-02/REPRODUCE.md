# Stage 02 — Воспроизведение

## 1. Требования

- Python 3.11 (проверено на 3.11.9).
- `pytest` 8.x, `jsonschema` 4.x, `hypothesis` 6.x (Stage 02 использует только stdlib + эти пакеты; backend/PostgreSQL/Browser не требуются).
- Публичный checkout `artemnoor/andromeda` на `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`) — только для real-data теста/анализа bundle. Не production и не приватный архив.

## 2. Проверка модели

```powershell
cd db-v2/stage-02
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'

python validation/build_model.py
# ожидаемо: domains 14, entities 96, attributes 657, relationships 190,
# invariants 50, requirements 66, evidence 26, lifecycles 54

python validation/validate_model.py
# ожидаемо: issues: 0

python validation/validate_model.py --json
```

`build_model.py` пересобирает `domain-model.json`, CSV и `conceptual-erd.mmd` из `validation/model_data.py`, `model_relations.py`, `model_registry.py`. Если меняете модель — меняйте источник и пересобирайте; JSON Schema проверяется валидатором.

## 3. Тесты

```powershell
$env:ANDROMEDA_PRODUCT_ROOT='C:\path\to\andromeda-70d780f'
python fixtures/build_fixtures.py
python -m pytest tests -q
```

Ожидаемо (финальный прогон): **все тесты passed**, один real-data тест выполняется при наличии `ANDROMEDA_PRODUCT_ROOT`; без checkout он **skipped** (не PASS). Логи/сводка — `raw-results/`.

Отдельные группы:

```powershell
python -m pytest tests/test_model_validation.py tests/test_negative_instances.py tests/test_structural_negatives.py -q
python -m pytest tests/test_place_aggregation.py tests/test_requirements.py -q
python -m pytest tests/test_property_metamorphic.py -q
python -m pytest tests/test_real_data.py -q
```

Property-based тесты используют Hypothesis `derandomize=True` и фиксированный seed `20261215` в явных metamorphic-проверках; при падении Hypothesis печатает минимальный контрпример.

## 4. Анализ реального bundle (read-only)

```powershell
$env:ANDROMEDA_PRODUCT_ROOT='C:\path\to\andromeda-70d780f'
python validation/analyze_real_bundle.py
```

Ожидаемо: 940 пулов, 2571 связей, сумма пулов 7356, наивное соединение 10758, 50 пулов без places, 32 нулевых, 450 пулов >1 предложения, 152 плана/14 165 строк. Результат — `raw-results/bmstu-bundle-analysis.json`. Скрипт не изменяет product repo и не публикует строки, кроме уже публичных примеров каталога.

## 5. Свидетельства и ограничения

- `evidence-register.csv` — 26 свидетельств: официальные URL/дата/хэш/фрагмент и product/Stage 01 артефакты.
- Официальные страницы ИТМО/УрФУ получены 2026-12-15; хэши — SHA-256 полного HTML на момент получения. Страницы могут измениться; хэш фиксирует использованный снимок.
- Полные HTML-копии внешних страниц не публикуются; публикуются URL, хэш, дата и короткие цитируемые фрагменты.
- `ANDROMEDA_PRODUCT_ROOT` должен указывать на локальный публичный checkout; путь не хардкодится в артефактах.
- Production/БД/бэкапы/Directus/Playwright/DAM/PDF не проверяются и не требуются для Stage 02.

## 6. Чистота публикации

Проверить перед публикацией (после финального изменения файлов):

```powershell
python validation/checksums.py --write
python validation/checksums.py --verify
python validation/preflight.py
```

`preflight.py` проверяет обязательные артефакты, JSON/CSV, JSON Schema/модель, Mermaid, относительные ссылки, отсутствие секретов/PII/локальных путей, checksums; результат — `raw-results/preflight.json`. В Stage 02 нет `.env`, паролей, токенов, персональных данных, production-дампов, приватных исходников. Локальные пути в отчётах заменены на относительные; `ANDROMEDA_PRODUCT_ROOT` — параметр окружения и не входит в артефакты.
