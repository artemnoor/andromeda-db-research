# Stage 02.1 — PROGRESS

> Ветка: `db-v2/stage-02-domain-model` от Stage 01 `d657348e07eefe6c0432b76430ee47afd743df93`. Продукт: `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, head `d1f4c7a92b60`). Дата: 2026-12-15. Stage 03 не начат.

## 1. Исходное состояние (до изменений, коммит `81cad56`)

- `validate_model.py`: 0 issues; `pytest -q` с product checkout: **226 passed**.
- Подтверждены внешним ревью критические дефекты A (места), B (два движка агрегации), C (контекст мест), D (темпоральность), E (композиция исключений).
- Зафиксированы контрпримеры CE-01…CE-26 и исходные результаты в `counterexamples.csv`.

## 2. Выполненные направления Stage 02.1

| Направление | Статус | Артефакты |
|---|---|---|
| 1. Семантика приёмных мест (A) | PASS | `seat_semantics`, `beneficiary_refs`, `query_kind`, `ADM-010` bounds/completeness/coverage; `place_aggregation.py`; AP-01/01b/02b…AP-29; `admission-model.md` |
| 2. Согласованность механизмов проверки (B) | PASS | `semantic_engine._check_aggregates_common_oracle` → единый агрегатор; `test_aggregate_validator.py`; 20 мутаций killed |
| 3. Неполный контекст/математика мест (C) | PASS (в поддержанных операциях) | C1–C10; конечный множественный оракул; bounds; `test_place_edges.py`; AP-18/19/20/24; согласованные unknown-периоды |
| 4. Темпоральность (D) | PASS | `known_at` strict; `bitemporal_value_at`; `retro_correct`/status_history; timezone events; half-open/empty/unknown/open; `temporal-semantics.md`; D1–D7 tests |
| 5. Правила поступления/исключения (E) | PASS | композиция эффектов/конфликтов, priority только для конфликта, tie→indeterminate, unknown≠false, valid_period/category/rule_set, add_condition отделён; 20+ tests; real BMSTU rule tree |
| 6. Идентичность/происхождение | PASS (reference) | валидация merge/unmerge/split/rename; сохранение target-правок/связей; candidate evidence+decision; dedupe observations; `identity-model.md` §10 |
| 7. Минимальная достаточность | PASS | `entity-justification.csv` (96), `model-complexity-review.md`; A 96/671/190/50; B 90 в обязательном графе +5 optional +1 deferred; 0 redundant |
| 8. Реальные университеты | PASS/PARTIAL | МГТУ 940/2571 полная конвертация; ИТМО AI360+таблица плана; УрФУ PDF плана №9285 v1; source-check tests; EV-027…EV-030 |
| 9. T45 | PARTIAL / OPEN | ограниченная авторская проверка ТГУ (EV-031), `t45-limited-validation.md`; не blind |
| 10. Реальные совместные программы | BLOCKED/PARTIAL | официальный документ не найден; synthetic only |
| 11. Инварианты | PASS | `invariant-coverage.csv` (50); формулировки ADM/TMP синхронизированы; targeted negative tests |
| 12. AS-IS→TO-BE | PASS | 57 строк; `REL-...` заменено на конкретные `ORG-005;PRG-008;ADM-020;PRV-007`; traceability tests |
| 13. Тесты/мутации | PASS | 334 passed / 0 failed / 0 skipped (с product+university docs); `test-coverage.csv`; 20/20 killed (M01–M20) |
| 14. Документация/реализация | PASS | counts 96/671/190/50/66/31/54; `semantic-contract.md`; preflight/checksums; Stage 03 terminology fixed |
| 15. Фундаментальное исследование | PASS | 29/29 проблем, 87/87 сценариев (55/29/2/1), 48/48 гипотез (25/13/10), 66/66 требований |
| 16. Независимое финальное ревью | PASS | `FINAL_REVIEW.md`, `independent-review-response.md`, `acceptance.md`, `GO-NO-GO.md` |
| 17. Точечная коррекция после `2590258` | PASS | D-38…D-40: покрытие запрошенных целей (union vs coverage completeness), обязательный `query_kind` без default, полный контекст; CE-27…CE-29; AP-26…AP-29 (33/57); M17–M20; 334 tests; открытые вопросы T45/таксономий/университетов перенесены в требования последующих этапов и не закрыты |

## 3. Журнал

- 2026-12-15: зафиксировано исходное состояние `81cad56` (226 passed); воспроизведены дефекты A–E.
- 2026-12-15: переписаны `place_aggregation.py` (seat semantics/query kinds/relations/bounds/context), `requirement_engine.py` (композиция исключений), `temporal_identity.py` (bitemporal/identity/dedupe); обновлён `semantic_engine.py` (единый агрегатор, unknown-ref cardinality, исправлен CLS-cycle TypeError).
- 2026-12-15: расширена модель (+14 атрибутов: ADM-008/009/010/014; 671 атрибут), обновлены ADM-инварианты/требования; 31 свидетельство.
- 2026-12-15: созданы fixtures AP v2 (29 cases/48 queries), новые тесты (`test_aggregate_validator`, `test_invariant_contracts`, `test_real_university_sources`, расширены place/edges/requirements/temporal/property); удалены wrapper-дубли.
- 2026-12-15: полный анализ МГТУ (940/2571; 890 exact/50 unknown; 127/127 offerings indeterminate; all-pools lower=173); расширены ИТМО/УрФУ; source-check с sha256; T45-ТГУ limited.
- 2026-12-15: mutation testing 16/16 killed; созданы entity-justification/invariant-coverage/test-coverage/counterexamples/defects D-22…D-37; обновлены review/acceptance/GO-NO-GO/REPRODUCE.
- 2026-12-15 (коммит `2590258`): финальная проверка: `validate_model.py` 0 issues; `pytest` 311 passed/0 failed/0 skipped (с `ANDROMEDA_PRODUCT_ROOT` и `ANDROMEDA_UNIVERSITY_DOCS`); `preflight`/checksums — после финальной сборки (см. `raw-results/`).
- 2026-12-15 (точечная коррекция поверх `2590258`): воспроизведены тремя новыми тестами неполное покрытие запрошенных целей (A=60, B отсутствует → не exact=60), отсутствие `query_kind` (скрытый default) и неполный/неизвестный контекст; исправлены `place_aggregation.py`, контракт и `INV-ADM-002`/`REQ-ADM-06/07`, описания `ADM-008/010`; добавлены раздельные `union_completeness`/`coverage_completeness`, `covered_targets`/`missing_targets`, обязательные известные `campaign_ref`/корректный `as_of`, `invalid_context`/`uncertain_scope`; добавлены AP-26…AP-29, CE-27…CE-29, D-38…D-40, мутации M17–M20; итоговый прогон — `validate_model.py` 0 issues, **334 passed/0 failed/0 skipped**, **20/20 killed**. T45, таксономии 16/22 и неполное покрытие университетов перенесены в требования последующих этапов и не закрыты.

## 4. Оставшиеся ограничения (не скрытые дефекты)

- T45 независимая слепая разметка — OPEN; ИТМО/УрФУ полные планы/стоимость/места/все строки не разобраны; реальное совместное соглашение не найдено.
- Две таксономии 16/22 — открытый вопрос; 18 conceptual/partial инвариантов; 7356 — сумма вместимостей пулов, не доказанная общая вместимость.
- Stage 03–05 (логическая архитектура, экспериментальная проверка, физическая реализация/миграция), production/parity/backup/Directus/Playwright не проверялись.
