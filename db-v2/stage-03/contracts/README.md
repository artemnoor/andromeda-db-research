# Stage 03 — формальные логические контракты

> 13 контрактов критических механизмов. Формат — JSON (`contracts/<id>.json`); семантика не зависит от конкретной библиотеки/фреймворка. Это логические контракты Stage 03, не готовность production; для каждого предусмотрены Stage 04 тесты и негативные сценарии.

| Контракт | Версия | Статус | Инварианты | Обязательные тесты (кратко) |
|---|---|---|---|---|
| [identity-resolution](identity-resolution.json) | 1.0.0 | designed_stage03_requires_stage04 | INV-IDN-001, INV-IDN-002, INV-IDN-003, INV-ORG-002, INV-PRG-001, INV-PRG-005, INV-TMP-001, INV-TMP-002 | same code different organizations -> no merge |
| [ingestion](ingestion.json) | 1.0.0 | designed_stage03_requires_stage04 | INV-PRV-001, INV-PRV-003, INV-PRV-005, INV-TMP-001, INV-TMP-003, INV-UNC-001, INV-IDN-003 | replay same key+payload no duplicates |
| [fact-acceptance](fact-acceptance.json) | 1.0.0 | designed_stage03_requires_stage04 | INV-PRV-001, INV-PRV-003, INV-PRV-004, INV-PRV-006, INV-TMP-001, INV-TMP-002, INV-TMP-003, INV-REF-001, INV-ADM-001, INV-ADM-005, INV-ADM-007, INV-ADM-002 | evidence without decision not accepted |
| [temporal-query](temporal-query.json) | 1.0.0 | designed_stage03_requires_stage04 | INV-TMP-001, INV-TMP-002, INV-TMP-003, INV-UNC-001, INV-PUB-002 | D1 observation not knowledge |
| [seat-aggregation](seat-aggregation.json) | 1.0.0 | designed_stage03_reference_stage02_engine | INV-ADM-001, INV-ADM-002, INV-ADM-006, INV-ADM-007, INV-UNC-001, INV-UNC-002 | Stage02 AP-01..AP-29 (33 cases/57 queries) including AP-01b 60/40, AP-26 partial coverage, AP-27 context errors, AP-28 unknown campaign, AP-29 ambiguous stage |
| [requirement-evaluation](requirement-evaluation.json) | 1.0.0 | designed_stage03_reference_stage02_engine | INV-ADM-003, INV-ADM-004, INV-TMP-001, INV-TMP-002, INV-UNC-001, INV-UNC-002 | Stage02 fixture requirements 17 cases + BMSTU real tree |
| [editorial-change](editorial-change.json) | 1.0.0 | designed_stage03_requires_stage04_S19 | INV-GOV-001, INV-GOV-002, INV-TMP-002, INV-TMP-003, INV-PRV-001, INV-PRV-004, INV-PUB-001, INV-PUB-002 | two authors same base -> one applies, other stale/conflict |
| [publication](publication.json) | 1.0.0 | designed_stage03_requires_stage04 | INV-PUB-001, INV-PUB-002, INV-GOV-001, INV-TMP-001, INV-TMP-003, INV-UNC-002, INV-REF-001 | prototype PG release manifest/one active/atomic switch/rollback |
| [projection-rebuild](projection-rebuild.json) | 1.0.0 | designed_stage03_requires_stage04 | INV-UNC-002, INV-GOV-002, INV-CAR-001, INV-REF-001, INV-TMP-002 | stale after edit/without rebuild denied |
| [semantic-search](semantic-search.json) | 1.0.0 | designed_stage03_conditional_stage04 | INV-GOV-002, INV-UNC-002, INV-CAR-001, INV-CAR-003, INV-REF-001 | access filters/revocation 100 queries |
| [access-revocation](access-revocation.json) | 1.0.0 | designed_stage03_prototype_smoke_requires_stage04 | INV-GOV-002, INV-GOV-001, INV-CAR-002, INV-PUB-001, INV-PRV-005 | prototype PG RLS allow/deny/revoke immediate |
| [extension-registration](extension-registration.json) | 1.0.0 | designed_stage03_prototype_smoke_requires_stage04 | INV-EXT-001, INV-EXT-002, INV-REF-001, INV-TMP-001, INV-ORG-005 | prototype PG extension_definition approved + typed_extension_value CHECK negative unapproved/wrong type |
| [recovery](recovery.json) | 1.0.0 | designed_stage03_requires_stage04 | INV-PUB-001, INV-PUB-002, INV-TMP-002, INV-PRV-005, INV-GOV-002 | Stage04 PITR restore to target; release restore manifest equality |

## Общие правила

- Любая команда изменения имеет идемпотентность: `idempotency_key + canonical payload digest`; тот же ключ с иным payload — конфликт, не повтор.
- Канонические данные меняются только через решение/принятие; опубликованное состояние — только через выпуск/активацию.
- Устаревшие/неполные/неизвестные данные не подменяются значениями по умолчанию; исходная история и свидетельства сохраняются.
- Права проверяются до выдачи данных, включая производные представления, поиск, кеш и экспорт.
- Ни один контракт не обещает распределённую exactly-once или атомарность между независимыми системами без протокола; наблюдаемое поведение при повторе задаётся явно.
- Ссылки на нормативную семантику Stage 02: `seat-aggregation` → `validation/place_aggregation.py` (`seat-aggregation-v2`); `requirement-evaluation` → `validation/requirement_engine.py`; `temporal-query` → `validation/temporal_identity.py`.
