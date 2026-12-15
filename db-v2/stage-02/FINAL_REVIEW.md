# Stage 02.1 — Final Review

> Ветка `db-v2/stage-02-domain-model`; база `d657348`; продукт `70d780f` (`v1.0.1`). Дата: 2026-12-15. **Stage 03 не начат.**

## 1. Резюме

Stage 02.1 устранил критические семантические противоречия внешнего ревью `81cad56` (80,3/100, NO-GO): Defects A–E и дополнительные D-22…D-37; точечная коррекция после `2590258` дополнительно закрыла D-38…D-40 (неполное покрытие запрошенных целей, отсутствие `query_kind`, неполный контекст). Модель стала строже в семантике мест (query_kind/seat_semantics/отношения/границы/покрытие целей/контекст), темпоральности (bitemporal/известное время/история), исключениях (композиция эффектов), идентичности (валидация операций/dedupe), а также в проверяемости (единый агрегатор, независимый конечный оракул, 20/20 мутаций, 334 теста). Документация, CSV/JSON и тесты синхронизированы; минимальная достаточность и все 50 инвариантов проаудированы.

**Итоговая оценка: 92,05 ≈ 92,1/100. Решение: CONDITIONAL GO.** Оценка не завышена: T45 независимая слепая проверка остаётся OPEN, полные данные/стоимость/места ИТМО/УрФУ не разобраны, реальное совместное соглашение не найдено, 18 инвариантов conceptual/partial, taxonomy 16/22 и production не закрыты.

## 2. Что проверено и с каким результатом

| Проверка | Результат | Доказательства |
|---|---|---|
| Модель/схема/структура | **PASS** — 0 issues | `validate_model.py`, `raw-results/model-validation.json`; counts 14/96/671/190/50/66/31/54 |
| Семантика мест (Defect A) | **PASS** — pool/accessible/dedicated/aggregate/observed разделены; dedicated unknown; неполное покрытие целей и контекст не дают exact | `fixtures/admission_places.json` (33 cases/57 queries); `test_place_aggregation.py`; `test_edge_cases_02_1.py`; `admission-model.md` |
| Единый агрегатор/валидатор (Defect B) | **PASS** — equal 100+100 → 100, 200 отклоняется; все 15 negative validator tests | `test_aggregate_validator.py`; `semantic_engine.py`; mutation M02/M04/M05/M06/M08 |
| Контекст/математика мест (Defect C) | **PASS** — C1–C10, bounds, unknown scope, campaigns, finite-set oracle | `test_place_edges.py`, `test_place_aggregation.py`, `test_property_metamorphic.py` |
| Темпоральность (Defect D) | **PASS** — D1–D7, bitemporal, history, timezone, half-open/unknown/open | `test_temporal_identity.py`; `temporal-semantics.md`; mutation M11/M12 |
| Исключения (Defect E) | **PASS** — композиция, priority conflicts, unknown≠false, expiry/category/rule-set | `test_requirements.py`; real BMSTU rule tree; mutation M07/M13/M14 |
| Идентичность/dedupe | **PASS** — merge/unmerge/split validation, target edits, relations, evidence+decision, conflicting observations | `test_temporal_identity.py`; `identity-model.md` §10; M15/M16 |
| Минимальная достаточность | **PASS** — 96 строк; B=90 в обязательном графе +5 optional +1 deferred; 0 redundant | `entity-justification.csv`; `model-complexity-review.md` |
| Инварианты | **PASS (с ограничениями)** — 50 статусов; 32 executable + 18 conceptual/partial; targeted negative tests | `invariant-coverage.csv`; `test_invariant_contracts.py`; `business-invariants.csv` |
| Реальный МГТУ | **PASS** — 940/2571 полностью; 890 exact/50 unknown; 7356 не общая вместимость | `analyze_real_bundle.py`; `raw-results/bmstu-bundle-analysis.json`; test_real_data |
| ИТМО/УрФУ | **PASS/PARTIAL** — реальные планы/нагрузка/структура; source-check sha256 | `fixtures/real_itmo_slice.json`, `real_urfu_slice.json`; `test_real_university_sources.py`; EV-027…030 |
| T45 | **PARTIAL / OPEN** — ограниченная авторская проверка ТГУ; не blind | `t45-limited-validation.md`; EV-031 |
| Совместная программа | **BLOCKED/PARTIAL** — официальный документ не найден; synthetic only | `university-validation.md` §6; `test_joint_program` |
| Тесты | **PASS** — 334 passed/0 failed/0 skipped (product+docs) | `raw-results/test-summary.json`, `test-coverage.csv` |
| Мутации | **PASS** — 20/20 killed (M01–M20) | `raw-results/mutation-testing/summary.json` |
| Трассировка | **PASS** — 29/87 (55/29/2/1)/48 (25/13/10)/66/57 | CSV + `test_traceability.py` |
| Публикация/preflight | **PASS** — 0 issues, 0 checksum errors; нет секретов/локальных путей/бинарников | `preflight.py`, `checksums.sha256` |

## 3. Оценка по критериям

| Критерий | Вес | Оценка | Основание |
|---|---:|---:|---|
| Полнота предметной области | 15% | 92 | 14 доменов/96 сущностей/671 атрибут; все трассировки; расширенные реальные вузы; T45/joint/полные данные не закрыты |
| Семантическая корректность | 20% | 94 | Критические A–E устранены; единый контракт; 29 контрпримеров; консервативные границы и честный МГТУ; taxonomy/18 conceptual ограничивают |
| Качество сущностей и связей | 15% | 92 | Аудит 96 сущностей; 190 связей; INV-REF/unknown cardinality; высокая гранулярность/частичное дублирование reference-свойств |
| Универсальность и расширяемость | 15% | 87 | 3 вуза + ТГУ limited; реальные планы; T45 open; joint не подтверждён |
| Формализация инвариантов | 10% | 92 | 50 классифицированы; 32 executable с тестами; 18 conceptual/partial; INV-GOV-001 частично |
| Тестирование и воспроизводимость | 15% | 96 | 334 теста, 20/20 мутаций, finite-set oracle, property/metamorphic, source-check, preflight/checksums |
| Готовность к логической архитектуре | 10% | 90 | semantic-contract/ADR-011/012; границы этапов; открытые вопросы Stage 03/04 |
| **Итого** | **100%** | **92,05** | **CONDITIONAL GO** |

## 4. Внешние и собственные дефекты

- Внешние критические A–E: воспроизведены (CE-01…CE-20), исправлены, регрессии/мутации подтверждают.
- Дополнительные: D-31 терминология Stage 03; D-32 неполный анализ МГТУ; D-33 недостаточная проверка ИТМО/УрФУ; D-34 T45/joint; D-35 минимальная достаточность/инварианты/тесты; D-36 TypeError CLS-cycle; D-37 unknown-reference cardinality. Все исправлены/ограничения явно зафиксированы; критических неисправленных нет.
- Точечная коррекция после `2590258` (CE-27…CE-29): D-38 — неполное покрытие запрошенных целей (`union_completeness` отдельно от `coverage_completeness`, `partial_lower_bound` с `lower_bound` известной части, не `exact=60`); D-39 — отсутствие `query_kind` теперь ошибка входа без скрытого default; D-40 — обязательные известные `campaign_ref`/корректный `as_of`, `invalid_context` для неполного/неизвестного контекста и неизвестной кампании распределения; `exact` допускается только при полном известном контексте, полном объединении и полном покрытии целей. Добавлены AP-26…AP-29, M17–M20; оценка не повышалась, ограничения ниже остаются открытыми.

## 5. Ограничения и условия (не скрываются; перенесены в требования последующих этапов)

> T45, таксономии 16/22 и неполное покрытие университетов **не закрыты**; они перенесены в требования последующих этапов (`GO-NO-GO.md` §3, `OPEN_QUESTIONS.md`).

1. T45 независимая слепая разметка — OPEN; ограниченная авторская проверка ТГУ не закрывает T45.
2. Полные учебные планы (все строки/кредиты/формы контроля), распределения мест, стоимость ИТМО/УрФУ — не разобраны полностью; реальное совместное соглашение не найдено.
3. 16/22 таксономии — открытый вопрос; 14 915/4 240 не переклассифицируются.
4. 18 инвариантов conceptual/partial требуют Stage 03/04/человеческого/внешнего решения.
5. Агрегатор консервативен: для трёх и более множеств с неполными отношениями воздерживается; 7356 не общая вместимость.
6. Production/БД/бэкапы/Directus/Playwright не проверялись; Stage 03 — логическая архитектура, Stage 04 — эксперимент, Stage 05 — физическая реализация/миграция.

## 6. Решение

**CONDITIONAL GO** для Stage 03 при условиях `GO-NO-GO.md` §3; не GO на production и не подтверждение полной универсальности. Stage 03 не начат.
