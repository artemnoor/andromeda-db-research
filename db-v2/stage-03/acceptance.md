# Stage 03 / 03.1 — acceptance (30 критериев + A–F)

> Статусы: PASS / FAIL / PARTIAL / BLOCKED / NOT_APPLICABLE. PASS здесь означает выполнение критерия **логической архитектуры Stage 03** с указанными доказательствами; это не production-готовность и не PASS экспериментов Stage 04. OPEN/PARTIAL ограничения перенесены в `open-obligations.csv` и не маскируются.

| # | Критерий Stage 03 | Статус | Фактическое покрытие/доказательства | Ограничения |
|---:|---|---|---|---|
| 1 | Все 96 концептуальных понятий имеют обоснованную логическую проекцию | PASS | `conceptual-to-logical.csv` 96/96; `logical-model.json.conceptual_projection` 96; validator 0 issues; `MISSING_CONCEPT_PROJECTION` negative | — (обоснование в rationale/ADR) |
| 2 | Все существенные предметные отношения сохранены | PASS | `logical-relationships.csv` 207: 190/190 `REL-*` Stage02 + 17 механизмов; validator coverage/cardinality 0 issues | 17 механизмов — дополнительные, не Stage02-понятия |
| 3 | Канонические владельцы данных определены | PASS | `canonical_owner`/module_id у 101 компонента; canonical-ownership-review.csv (101); 96 projections; validator owner checks/negative `two canonical owners` | Владелец БД/суперпользователь вне модели |
| 4 | Нет необоснованного дублирования источников истины | PASS | один владелец значения; `accepted_fact` — квитанция canonical_target_ref/canonical_version_ref/value_digest без independent accepted_value; completeness proof — отдельное assertion; derived не canonical; canonical-ownership-review.csv 101; validator conflicting owner/attribute checks | — |
| 5 | Все 66 требований рассмотрены | PASS | `requirements-traceability.csv` 66/66; components union 66; validator/negative `lost requirement` | Часть PARTIAL_OPEN_DEPENDENCY (внешние/Stage04/05) |
| 6 | Все 50 инвариантов имеют стратегию исполнения | PASS | `invariant-enforcement.csv` 50/50 (32 executable + 18 conceptual/partial), mechanisms/limits/bypass/residual; validator class check | 18 не все SQL; часть human/external/Stage04 — не названы гарантированными |
| 7 | Все 29 публичных проблем Stage01 рассмотрены | PASS | `problem-traceability.csv` 29/29; validator ids match Stage01 public register | P-04/P-21/P-25/P-26/P-27/P-28/P-32/P-33 closure product Stage05/06 |
| 8 | Все 48 гипотез имеют решение о применимости | PASS | `hypothesis-adoption.csv` 48/48; research_status 25/13/10 preserved; adoption IMPLEMENT/CONDITIONAL/DEFER/REJECT; validator status/adoption checks | H12.1/H14.2/H19.x/H21.x deferred; H16.2 conditional |
| 9 | Все 87 сценариев исследования сопоставлены с архитектурой | PASS | `research-scenario-mapping.csv` 87/87; logical components/mechanisms/contracts; validator rows/refs | Сопоставление аналитическое, не PASS испытаний |
| 10 | Семантика приёмных мест сохранена | PASS | `admission-architecture.md`; `adm.seat_allocation/allocation_relation/seat_aggregate`; `contracts/seat-aggregation.json`; guard/PG T06; severity completeness proof/v3 (14+ cases); Stage02 334 tests + regression all 57 fixture queries; mutation M01–M06/M19/M20/M25–M27 killed; PG16 T06/T18 | API/UI/клиенты должны перейти на query_kind (Stage06/P-04/P-25) |
| 11 | Идентичность объектов определена | PASS | `identity-resolution.md`; `idn.*`/scoped external/designation; guard + PG T01/T04; contract; mutation M07/M08 | T45/H01.1/H01.3 open; human decisions |
| 12 | Бивременность определена | PASS | `temporal-model.md`; `temporal_policy` для 101; guard/PG T02; contract temporal-query; D1–D7 Stage02 | PG16/real volume/WAL Stage04/05; NULL-периоды требуют разметки |
| 13 | Происхождение информации обеспечено | PASS | `provenance-model.md`; `prv.*` chain + accepted_fact receipt; contracts; PG T03/T09; validator provenance; mutation M11 | 0 сохранённых артефактов/104 pool gap/ранги источников OPEN |
| 14 | Импорт предусматривает проверку и идемпотентность | PASS | `ingestion-pipeline.md`; `ing.ingestion_run/idempotency_record`; contract ingestion; guard idempotency; PG T12; mutation M12 | Полный pipeline/OCR/LLM не реализован; S17/H19 deferred |
| 15 | Расширяемость не разрушает типизацию | PASS | `extension-model.md`; ext.registry/typed values/vocabulary; contract; PG T07; mutation M15/M16; validator | H12.1 JSONB DEFER; T45/H12.3 затраты не доказаны |
| 16 | Публикация не допускает смешения выпусков | PASS | `publication-protocol.md`; pub.release/manifest/activation/event + outbox; contract; PG T05/T13; guard/negative; validator publication policies; mutation M17 | Физические triggers/права всего release — Stage05; production not tested |
| 17 | Определены транзакционные границы | PASS | `transaction-model.md`; контракты (13); PG T05/T10/T13; guard CAS/idempotency/revocation; mutation M12–M14/M17/M18 | H08.2 DEFER; распределённые гарантии не обещаются |
| 18 | Параллельное редактирование предусмотрено | PASS | `editorial-workflow.md`; proposal/revision/review/decision + CAS/version/idempotency/base release; contract editorial-change; PG T10 (5 editors CAS); mutation M14 | S19 (5 реальных редакторов) OPEN, не закрыт логической схемой |
| 19 | Права доступа учитывают проекции и поиск | PASS | `access-control.md`; RBAC/permission_grant/RLS/views/authorization_version/revocation; contract; PG T08; search/projection contracts; mutation M13 | Owner/DBA bypass, distributed security, Directus/Playwright/SSO/rate limit Stage05/06 |
| 20 | Производные данные не становятся источником истины | PASS | 9 derived components, derived_dependencies/status/digest; contract projection-rebuild; PG T11; guard freshness; validator derived policy; mutation M18 | Производительность/выбор materialization Stage04/05 |
| 21 | Сохранённые результаты связаны с версиями данных | PASS | `recommendation-architecture.md`; `car.saved_result` release/algorithm/policy refs, token_hash, server digest, events; PG T09; contract access-revocation; validator provenance/access | P-21/P-26/P-27/P-32 closure — продукт Stage05/06; legal retention OPEN |
| 22 | Таксономии рассмотрены | PASS | `classification-architecture.md`; ADR-025; `cls.taxonomy` separate 16/22; product facts/code refs; validator/requirements; compatibility CMP-10 | Назначение taxonomy-22/миграция 14 915/4 240 needs_review OPEN (Stage04/05) |
| 23 | Архитектура допускает масштабирование на несколько университетов | PASS | `scalability-model.md`; org scope/global/joint/external/derived; ADR-024; 1/10/30/100 сценарии/требования; validator module boundary; PG T01/T08 | Расчётные сценарии, не performance; T45/совместное соглашение OPEN |
| 24 | Восстановление и наблюдаемость предусмотрены | PASS | `recovery-model.md`; contract recovery; классы данных/сценарии/метрики/RPO-RTO проектные; PG rollback T13 | Production backup/PITR/RPO/RTO не проверялись; S17 открыт |
| 25 | Машинно-читаемая модель валидируется | PASS | `logical-model.json` + schema; validator 0 issues; `raw-results/logical-model-validation.json` | — |
| 26 | Негативные тесты валидатора выполнены | PASS | `tests/test_validator_negative.py` + `tests/test_stage031_validator_negative.py`: 41 passed (22 старых: 21 повреждение+позитив; 19 новых Stage03.1 content checks); `raw-results/validator-negative-tests.log` | — |
| 27 | Критические семантические регрессии отсутствуют в выполненных проверках | PASS | Stage02 fresh 334 passed; Stage03/03.1 full pytest 167 passed; regression imports aggregator/57 queries; guard/validator negative 41; mutation 35/35 killed (15 новых); PG16.12 prototype 18/18 | Выполненные проверки не заменяют Stage04; реальные ограничения задокументированы |
| 28 | Все открытые ограничения задокументированы | PASS | `open-obligations.csv` 24; `GO-NO-GO.md`; `OPEN_QUESTIONS.md`; `architecture-review.md`; `defects-and-fixes.csv` | — |
| 29 | Программа Stage 04 подготовлена | PASS | `stage04-test-plan.md` (EX-01…28, warm-up/окна/повторы/S17 protocol, T45, S15–S19/S17, открытые вопросы, критерии до запуска); `stage04-scenarios.csv` (42: SC-01…SC-42) | Stage 04 не выполнен; ни один сценарий не PASS |
| 30 | Не произошло преждевременной физической реализации | PASS | Нет DDL продукта/миграций/изменений backend/UI/БД; только изолированный prototype в `prototypes/`, удалён после прогона; продукт не изменялся | Прототип PG16.12 — smoke, не Stage05 |

## Итог
**30/30 критериев Stage 03/03.1 выполнены на логическом уровне; критические дефекты A–F исправлены (D-16…D-20) и подтверждены тестами/PG16.12 prototype**; открытые ограничения (T45, S15–S19/S17, taxonomy migration, ИТМО/УрФУ, совместное соглашение, production/backup/RPO/RTO/Directus/Playwright, 18 conceptual/partial, продуктовые P-04/P-21/P-26/P-27/P-28/P-32/P-33) явно перенесены в `open-obligations.csv`, `GO-NO-GO.md`, `OPEN_QUESTIONS.md`. Решение: **CONDITIONAL GO** к Stage 04 (не production). **FAIL/BLOCKED отсутствуют среди критериев Stage 03; BLOCKED/OPEN существуют как внешние ограничения и не выдаются за PASS.**


## Stage 03.1 — приёмка исправлений A–F

| Дефект | Статус | Доказательство |
|---|---|---|
| A — темпоральность unknown≠∞ | FIXED/RETESTED | `tests/test_temporal_semantics.py` 14 тестов; M21/M22 killed; PG16 T02/T06; `raw-results/counterexamples-baseline-guards.txt` |
| B — квитанция без stored accepted_value | FIXED/RETESTED | `tests/test_fact_receipt.py` 10 сценариев; M23/M24; PG16 T02 (нет колонки accepted_value, derived view, digest mismatch) |
| C — формальное доказательство полноты / seat v3 | FIXED/RETESTED | `tests/test_completeness.py` 16 тестов/14+ кейсов; M25–M27; PG16 T06/T18; Stage02 v2/57 queries unchanged |
| D — публикация/манифест/валидация/активация D1–D4 | FIXED/RETESTED | `tests/test_publication_lifecycle.py`; M28/M29; PG16 T05/T14/T17 (immutability, OLD+NEW, failed validation, concurrent activation) |
| E — fail-closed доступ/valid_period/server identity | FIXED/RETESTED | `tests/test_access_revocation.py` 14-сценарная матрица + filter; M30–M32; PG16 T08 |
| F — отзыв/MVCC/repeatable-read/emit gate | FIXED/RETESTED | `tests/test_access_revocation.py` f02/f03; M33; PG16 T08/T17 (RR gate forbidden, stale/revoked denied, lock wait); residual window документировано |

Итог Stage 03.1: **CONDITIONAL GO** к Stage 04, **не production**; открытые ограничения остаются в `open-obligations.csv`, `OPEN_QUESTIONS.md`, `GO-NO-GO.md`.
