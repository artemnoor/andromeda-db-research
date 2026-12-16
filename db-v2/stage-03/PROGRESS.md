# Stage 03 / 03.1 — PROGRESS

> Ветка: `db-v2/stage-03-logical-architecture` от принятого Stage 02 `57d023dcbe33d27999d93624cdde00a0b5060d3e`. Продукт: `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`, схема `d1f4c7a92b60`). Дата Stage 03.1: 2026-12-16. **Stage 04 не начат; физическая реализация/миграции/backend/UI/БД продукта не выполнялись; production не затрагивался.**

## 1. Исходный quality gate Stage 02 (выполнен до/для Stage 03 и повторяется в Stage 03.1)

| Проверка | Статус | Факт | Артефакт |
|---|---|---|---|
| Stage02 свежий pytest (product+university docs) | PASS | **334 passed / 0 failed / 0 skipped**; historical `stage-02/raw-results/pytest.txt` 311 не изменялся | `raw-results/stage02-quality-gate-pytest-raw.txt`, `.xml` |
| Stage02 checksums / validate_model | PASS | 0 errors; 0 issues; counts 14/96/671/190/50/66/31/54 | `raw-results/stage02-checksums-verify.txt`, `stage02-model-validation-rerun.txt` |
| Stage02 не изменялся Stage 03/03.1 | PASS | все правки только в `db-v2/stage-03/` + глобальные `PROJECT_STATE/DECISIONS/OPEN_QUESTIONS/README` | git diff; checksums |
| Историческое расхождение test-summary 334 vs pytest.txt 311 | DOCUMENTED | задокументировано, historical не переписан; свежий лог получен | `raw-results/stage02-quality-gate-pytest-raw.txt` |

## 2. Stage 03 (2026-12-15) — выполнено ранее

| # | Работа | Статус | Артефакт |
|---|---|---|---|
| 1 | Применение 11 этапов исследования (48 гипотез/87 сценариев) | PASS | `hypothesis-adoption.csv`, `research-scenario-mapping.csv` |
| 2 | Логическая модель (16 модулей, 99 компонентов, 204 отношения, 96 проекций, 671 атрибут) | PASS (исторический срез; в 03.1 — 101/207) | `logical-model.json`, schema, CSV, Mermaid |
| 3–10 | Идентичность/время/provenance/ingestion/publication/extensions/derived/access/scalability/recovery/cost | PASS (дизайн + изолированные guards/prototype) | профильные docs/contracts/ADR-013…027 |
| 11 | Проверка архитектуры | PASS (исходно 44 passed, negative 22, mutation 20/20, PG17 13/13) | historical `raw-results/`, `defects-and-fixes.csv` D-01…D-15 |
| 12–15 | Ревью 8 ролей, трассировка, программа Stage 04, публикация ветки | PASS | `acceptance.md`, `FINAL_REVIEW.md`, `GO-NO-GO.md`, `REPRODUCE.md` |

## 3. Stage 03.1 (2026-12-16) — устранение дефектов A–F

| # | Работа | Статус | Факт/артефакт |
|---|---|---|---|
| 1 | Воспроизведение дефектов A–F до исправлений | DONE | `raw-results/counterexamples-baseline-guards.txt`, `counterexamples.csv` (A–I), `defects-and-fixes.csv` D-16…D-23 |
| 2 | Defect A: темпоральность (unknown ≠ ∞, open/half-open/empty, supersedes/retraction/status_history/partial corrections/future change/value equality/timezone) | FIXED | `validation/logical_guards.py`; `tests/test_temporal_semantics.py` 14 тестов; M21/M22 killed; `contracts/temporal-query.json` 1.1.0; `temporal-model.md`; PG16 T02/T06 |
| 3 | Defect B: квитанция `prv.accepted_fact` без stored accepted_value; canonical refs+digest+schema/type/canonicalization; derived read | FIXED | `prv.accepted_fact` attrs/constraints; `tests/test_fact_receipt.py` 10 сценариев; M23/M24; `contracts/fact-acceptance.json` 1.1.0; `provenance-model.md`; ADR-029; PG16 T02 (нет колонки accepted_value, derived view, digest mismatch) |
| 4 | Defect C: формальное доказательство полноты корпуса `prv.completeness_proof` + `seat-aggregation-v3`; preservation v2 | FIXED | компонент + attrs/constraints; `tests/test_completeness.py` 16 тестов/14+ кейсов; M25–M27; `completeness-contract.md`; `seat-aggregation.json` 1.1.0; ADR-028; PG16 T06/T18; Stage02 AP-01b/AP-26 reference unchanged |
| 5 | Defect D1–D4: immutable release content + append-only validation + activation state; FSM; OLD+NEW guards; DELETE запрещён; validation→manifest_digest; required components/closure/digest; serialized activation/outbox | FIXED | `pub.release_validation` компонент + attrs; `pub.release/manifest/activation` changes; `tests/test_publication_lifecycle.py`; M28/M29; `publication-protocol.md`; `concurrency-contract.md`; ADR-030; PG16 T05/T14/T17 |
| 6 | Defect E/F: fail-closed scope (explicit/unrestricted/not_applicable/unknown/omitted), valid_period, server identity, row filter; epoch shared/exclusive emit gate; RR snapshot forbidden; residual window documented | FIXED | `tests/test_access_revocation.py` 14-сценарная матрица + concurrency; M30–M33; `access-control.md`; `concurrency-contract.md`; ADR-031; PG16 T08/T17 |
| 7 | Идемпотентность/outbox: атомарная локальная модель insert-on-conflict, длинная state machine, effect+processed_event atomic | FIXED | `tests/test_idempotency_outbox.py` 11 сценариев; M12/M34; `transaction-model.md`; ADR-033; PG16 T12/T13/T16 |
| 8 | Идентичность/внешние ID: serialized merge/split/unmerge + cycle after lock; overlap classification/reuse/decision | FIXED | `tests/test_identity_concurrency.py`; M35; `identity-resolution.md`; ADR-032; PG16 T01/T04/T15 |
| 9 | Расширения: owner/applies_to/cardinality/unit/unit_policy/version/archive/duplicate/core_conflict; typed values/cardinality/duplicate | FIXED | `tests/test_extensions.py`; M15/M16; `extension-model.md`; `extension-registration.json` 1.1.0; PG16 T07 |
| 10 | Минимальная достаточность/согласованность: 101 компонент/207 отношений, механизменные attributes, canonical ownership review, complexity review, invariant test coverage, mutation classification | DONE | `architecture-complexity-review.md`, `canonical-ownership-review.csv` (101), `invariant-test-coverage.csv` (50), `mutation-classification.csv` (35), `logical-model.json` v1.1.0-stage03.1, CSV/schema/Mermaid |
| 11 | Расширенная программа Stage 04 (EX-19…EX-28, warm-up/окна/повторы/S17 protocol, 42 сценария), ревизия 24 обязательств | DONE | `stage04-test-plan.md`, `stage04-scenarios.csv` (42), `open-obligations.csv` (24 обновлены, OB-23 отмечен PG16.12 prototype 18/18 выполнено/clean deploy остаётся) |
| 12 | Проверки Stage 03.1 | PASS | validator 0 issues; full pytest **167 passed**; validator negative **41 passed** (22 старых + 19 новых); mutation **35/35 killed** (20 старых + 15 новых); PG16.12 isolated prototype **18/18 checks** (server_version=16.12); failure attempts сохранены; preflight/checksums — см. `raw-results/` |

## 4. Хронология Stage 03.1

- 2026-12-16: зафиксированы исходные контрпримеры A–F (`raw-results/counterexamples-baseline-guards.txt`).
- 2026-12-16: обновлены определения/логическая модель (101 компонент/207 отношений/1202 строки атрибутов); добавлены `prv.completeness_proof`, `pub.release_validation`, механизменные attributes, LREL-X16–X18; validator 0 issues.
- 2026-12-16: переписаны логические guards, контракты 1.1.0 (8 обновлённых), ADR-028…033; добавлены тесты A–F/идемпотентность/outbox/идентичность/расширения/contract consistency/negative validator (167 passed/41 negative).
- 2026-12-16: mutation testing 35/35 killed; 15 новых M21–M35 с проверкой наблюдаемого состояния; классифицировано.
- 2026-12-16: PostgreSQL 16.12 isolated prototype (не production, не чужой кластер) — первая попытка 15/18 failed (3 ошибки схемы/данных этапа 03.1: cast text[]→jsonb, отсутствие cur.plan_component в registry, timestamp race в concurrency test); после исправлений **18/18 checks ok**; failed attempt зафиксирован в `raw-results/prototypes/pg-smoke-attempt1-stage031-failed.txt` и не удалялся; historical Stage03 PG17 smoke сохранён отдельно (`pg-smoke-results-stage03-pg17.json`, `pg-smoke-raw-stage03-pg17.log`).
- 2026-12-16: Stage02 fresh regression 334 passed/0 failed/0 skipped, checksums 0, validate 0 (повторно перед финалом); preflight/checksums/evidence index обновлены; локальные пути санитизированы.

## 5. Открытые ограничения (не закрыты Stage 03.1)

- T45 (независимая слепая разметка нового вуза) — OPEN; S15/S16 нагрузочные окна, S17 реальная стоимость/тарифы, S19 пять реальных редакторов — OPEN/PARTIAL; расширенный протокол измерений в `stage04-test-plan.md` §5, но эксперименты Stage 04 не выполнены.
- ИТМО/УрФУ полные данные, реальное совместное соглашение, taxonomy 16/22 миграция 14 915/4 240 needs_review, разметка historical NULL-периодов/областей/баллов — OPEN/PARTIAL.
- 18 conceptual/partial инвариантов остаются явно residual/human/external/Stage04 (в `invariant-test-coverage.csv` не превращены в PASS).
- Production parity/backup/PITR/RPO/RTO/Directus/Playwright/SSO/rate limit/юридические сроки retention — OPEN/BLOCKED; production не опрашивался.
- Owner/DBA/SECURITY DEFINER bypass и остаточное сетевое окно между финальным emit gate и отправкой байтов — явно задокументированы (не скрыты).
- Физическая DDL/индексы/партиции/JSONB/нагрузка/Lock timeout/Retry — Stage 05; Stage04 не начат.
- P-04/P-21/P-25/P-26/P-27/P-28/P-32/P-33 closure — Stage 05/06.

## 6. Решение

**CONDITIONAL GO** к Stage 04 (экспериментальная проверка), **не GO на production** и не разрешение на физическую реализацию/миграции Stage 05 до Stage 04. Оценка Stage 03.1 — `FINAL_REVIEW.md` / `GO-NO-GO.md`; условия — `open-obligations.csv`.
