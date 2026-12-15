# Stage 02 — PROGRESS

> Ветка: `db-v2/stage-02-domain-model` от проверенного коммита Stage 01 `d657348e07eefe6c0432b76430ee47afd743df93`.
> База продукта: `artemnoor/andromeda` `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, head `d1f4c7a92b60`).
> Дата: 2026-12-15. Stage 03 не начат.

## Статус блоков

| Блок | Статус | Артефакты |
|---|---|---|
| 0. Проверка исходников, ветки, SHA, границ | PASS | `PROGRESS.md`, `evidence-register.csv` |
| 1. Границы предметной области, категории A/B/C, терминология | PASS | `domain-scope.md`, `domain-boundaries.md`, `glossary.md` |
| 2. Сущности, атрибуты, связи, идентичность, жизненные циклы | PASS | `domain-model.md`, `domain-model.json`, `entities.csv`, `attributes.csv`, `relationships.csv`, `identity-model.md`, `lifecycle-model.md`, `conceptual-erd.mmd` |
| 3. Формализация инвариантов и темпоральности | PASS | `business-invariants.csv`, `temporal-semantics.md`, `uncertainty-model.md` |
| 4. Предметные модели приёма, планов, provenance, классификации | PASS | `admission-model.md`, `curriculum-model.md`, `provenance-semantics.md` |
| 5. Расширяемость и альтернативы | PASS | `extensibility-model.md`, `alternatives.md`, `ADR/` |
| 6. Проверка на реальных университетах (МГТУ, ИТМО, УрФУ) | PASS | `university-validation.md`, `fixtures/real_*.json`, `evidence-register.csv` |
| 7. Машинная модель, JSON Schema, валидатор, семантический движок | PASS | `domain-model.schema.json`, `validation/` |
| 8. Тесты, property-based, метаморфные, негативные тесты валидатора | PASS | `tests/`, `raw-results/` |
| 9. Трассировка AS-IS→TO-BE, 29 проблем, 87 сценариев, 48 гипотез, требований | PASS | `as-is-to-to-be.csv`, `problem-traceability.csv`, `research-scenario-mapping.csv`, `requirements-traceability.csv` |
| 10. Независимое критическое ревью, исправления, финальная оценка | PASS | `FINAL_REVIEW.md`, `defects-and-fixes.csv`, `acceptance.md`, `GO-NO-GO.md` |
| 11. Публикация ветки и проверка свежим клоном | PASS | финальный коммит ветки, `REPRODUCE.md` |

## Журнал выполнения

- 2026-12-15: склонирована ветка `db-v2/stage-01-audit` (`d657348`), проверено совпадение с `andromeda` `v1.0.1` (`70d780f`). Рабочая ветка создана от `d657348`. Подготовлены границы и словарь.
- 2026-12-15: собран черновик модели (домены, сущности, атрибуты, связи, инварианты, жизненные циклы), сгенерированы CSV/JSON/ERD.
- 2026-12-15: получены официальные сведения ИТМО (`itmo.ru/sveden/struct/`, `abit.itmo.ru/programs/bachelor...`) и УрФУ (`urfu.ru/ru/instituty/`, `/ru/filialy/`, `programms.edu.urfu.ru`), зафиксированы URL/дата/хэши/фрагменты.
- 2026-12-15: реализованы JSON Schema, валидатор модели, семантический движок, эталон агрегации мест, движок требований, темпоральные/идентичностные проверки; тесты и негативные сценарии выполнены (см. `raw-results/`).
- 2026-12-15: выполнено критическое ревью по 6 направлениям, дефекты зафиксированы в `defects-and-fixes.csv` и исправлены; обновлены `PROJECT_STATE.md`, `DECISIONS.md`, `OPEN_QUESTIONS.md`.

- 2026-12-15: финальная проверка: `validate_model.py` — 0 issues; `pytest` — **226 passed, 0 failed, 0 skipped** (public product checkout); реальный bundle — 940/2571/7356/10758; срезы МГТУ/ИТМО/УрФУ — 0 issues. См. `raw-results/test-summary.json`, `raw-results/bmstu-bundle-analysis.json`.
- 2026-12-15: критические проходы 1–6 выполнены; дефекты D-01…D-21 исправлены, две таксономии 16/22/T45/joint real/plans ITMO/UrFU/18 conceptual — открытые ограничения; итог **CONDITIONAL GO**, Stage 03 не начат.
