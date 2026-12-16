# Происхождение данных и доказательства (provenance)

> Компоненты: `prv.source`, `prv.source_artifact`, `prv.document`, `prv.document_edition`, `prv.document_fragment`, `prv.observation`, `prv.claim`, `prv.evidence_link`, `prv.contradiction`, `prv.accepted_fact`, `prv.source_priority_policy`, `prv.resolution_task`; решения/контракты: `fact-acceptance`, `ingestion`, `temporal-query`, `editorial-change`; инварианты `INV-PRV-001…006`, `INV-TMP-001…003`, `INV-UNC-001`; гипотезы H05.1/H05.2/H06.1 (REJECT), H06.2 (IMPLEMENT), H14.1 (IMPLEMENT), H15.1–H15.3 (REJECT); ADR-014, ADR-022.

## 1. Слои и различения

```
prv.source (издатель/канал/система, authority_level — заявленный ранг, не истина)
  → prv.source_artifact (URL, fetched_at, content_type, sha256, byte_size, http_status, storage_status: stored/omitted_by_request/privacy/not_captured/unavailable)
      → prv.document (issuer_ref, series, document_number — уникальность только в области издателя/серии, title, type, language, status)
          → prv.document_edition (edition_label, approval/publication dates, effective_period, content_digest, supersedes/replaced_by, artifact_refs, status)
              → prv.document_fragment (artifact_ref, locator_type/value, quoted_text optional, fragment_digest, availability_status: available/missing/withheld/not_captured)
                  → prv.observation (dataset_name, extraction_method, observed_at, raw_value verbatim, extraction_status ok/partial/failed/not_extracted, recorded_at)
                      → prv.claim (subject_ref, predicate from registry, typed value, scope_refs, valid_period, observation_ref, claim_status candidate/accepted/rejected/conflicted/superseded, asserted_at, version)
                          → prv.evidence_link (claim_ref, observation_ref, fragment_ref optional, evidence_role supports/contradicts/mentions/contextualizes, strength, quoted_text optional, availability_status, created_at)
                              → prv.contradiction (subject/predicate/scope, ≥2 claim_refs, open/resolved/dismissed, decision_ref/rule + rationale при разрешении)
                                  → gov.editorial_decision (актор/время/основание/before-after/evidence_refs)
                                      → prv.accepted_fact (квитанция: claim_refs ≥1, subject_ref, predicate, canonical_target_ref, canonical_version_ref, value_digest, value_type, schema_version, canonicalization_version, scope_refs, valid_period, decision_ref, release_ref, status accepted/retracted/superseded/stale; accepted_value НЕ хранится)
```

**Ключевые различения:**
- Артефакт ≠ документ ≠ редакция ≠ выпуск ≠ публикация; копии одного документа — несколько артефактов/редакций.
- Наблюдение ≠ утверждение ≠ факт; наблюдение фиксирует что/когда/как извлечено; утверждение — proposition-кандидат; факт — принятое значение с основанием.
- Свидетельство ≠ доказательство истины: `evidence_link` поддерживает/опровергает/упоминает; наличие или отсутствие свидетельства не делает claim истинным/ложным.
- `prv.accepted_fact` — **квитанция принятия**: ссылается на `canonical_target_ref` + `canonical_version_ref` (единственный типизированный владелец/версия значения) + `predicate` + `value_digest` + `value_type` + `schema_version` + `canonicalization_version`; `accepted_value` — только вход операции принятия/производное чтение из канонической версии и НЕ хранится в квитанции. Receiver/derived read пересчитывает SHA-256 канонической сериализации и отвергает mismatch. Не создаёт второй универсальный источник значений/EAV.
- `prv.resolution_task` — производная очередь разрешения неоднозначностей/конфликтов/неизвестности; не удаляет claims/наблюдения; решение обязательно.

## 2. Классы данных с детальной прослеживаемостью

Детальная прослеживаемость обязательна (provenance_policy.required=true/evidence_chain или evidence_and_decision) для:
- распределений мест (`ADM-008`), отношений распределений (`ADM-009`), агрегатов (`ADM-010`) и цен (`ADM-018`);
- правил поступления/исключений (`ADM-012/013/014/015`), фактов (`ADM-016`);
- учебных планов/редакций/содержания/экземпляров (`CUR-002/006/007`) и классификаций (`CLS-005`);
- принадлежности/отношений организаций/программ/участия (`ORG-005/007/009`, `PRG-008`, `ADM-020`);
- статистики/проходных баллов (`ADM-019`);
- принятых фактов (`PRV-010`), идентификационных соответствий/изменений (`IDN-001/002`), рекомендаций/сохранённых результатов (`CAR-008/009`), выпусков/активаций/публикаций (`PUB-001/002/003`), решений/предложений (`GOV-004…007`), определений расширений (`EXT-003`).

Для малозначимых статических атрибутов/справочных значений не требуется отдельная универсальная строка факта: достаточно ссылки на источник/артефакт или версию справочника (`source_locator`/версия). `logical-model.json` содержит `provenance_policy` для каждого компонента; валидатор требует `required=true` для критических классов/понятий (`MISSING_PROVENANCE_POLICY`).

## 3. Связь факта с доказательствами

`accepted_fact` связан с одним или несколькими:
- `canonical_target_ref` + `canonical_version_ref` — единственная каноническая строка/версия-владелец значения; `predicate`/`value_digest`/`value_type`/`schema_version`/`canonicalization_version` фиксируют тип/сериализацию;
- `claim_refs` (≥1) — конкурирующие утверждения, из которых выбрано;
- `evidence_link` через claim → observation → fragment/artifact/document edition;
- `decision_ref` + rationale/actor/time (policy_ref может фиксировать применённую политику); evidence может отсутствовать только как явное исключение/ограничение (`availability_status=missing/withheld/not_captured`, `storage_status=omitted/privacy`), не как автоматическая истина;
- `release_ref` первого принявшего выпуска + `pub.release_manifest_entry` для всех включений в выпуски.

**Что можно установить:** источник, издатель, URL/финальный URL, checksum/content digest, редакцию документа, локатор (page/row/table/paragraph/anchor/other), дату получения/наблюдения/регистрации, метод извлечения и версию адаптера/модели, степень подтверждённости/роль/силу свидетельства, принятое решение и основание.

**Не требовать `quoted_fragment` обязательно:** цитата может отсутствовать, если доказательство надёжно воспроизводится другим способом (URL+sha256+локатор+редакция); `availability_status` явно фиксирует missing/withheld/not_captured. Наличие источника/цитаты не является доказательством истинности; внутренние документы и ПДн не публикуются автоматически (access classification `provenance_restricted`, raw artifact storage policy, retention policy).

## 4. Конфликты и приоритет источников

- Два конкурирующих утверждения/наблюдения сохраняются; `prv.contradiction` открывается со ссылками на ≥2 claim; разрешение требует `decision_ref`/правила и rationale; до решения принятый факт не выбран (кроме явного правила).
- `prv.source_priority_policy`: версионируемая (policy_key, scope, source_rank_rules, tie_breaker, version, valid_period, status); порядок импорта/URL/дата не выбирают победителя; tie без tie-breaker → `indeterminate`; применённая политика сохраняется в решении/квитанции; изменение политики не переписывает прошлые решения.
- **Политические ранги источников** (какой источник авторитетнее для какого предиката) — внешнее/редакционное решение; в Stage 03 механизм готов, содержание рангов остаётся OPEN (`OB-18`).
- **H06.1 (объединение свидетельств по корню) отклонено:** документы разных издателей с одинаковыми номерами — разные корни (`prv.document` scoped unique по issuer+series+number); H06.2 (правила приоритета) внедрено.

## 5. Хранение и удаление доказательств

- Артефакты/редакции/наблюдения/свидетельства неизменяемы; при недоступности/приватности/незахвате сохраняется явный статус и метаданные, а не подделанное содержимое.
- Retention/deletion регулируется `gov.retention_policy` (data_category, retention_period, revocation_behavior, deletion_behavior, legal_basis — без выдумывания сроков); после удаления/обезличивания сохраняется tombstone/аудит; право доступа к доказательствам отдельное (`view_evidence`).
- Сырые артефакты в проверенном bundle МГТУ: 551 artifact, 0 сохранённых (523 omitted_by_request, 24 privacy, 4 not_captured); 19 266 source_evidence с locator/claim, quoted_fragment NULL; 104 пула без bridge — всё это явные data gaps (P-05), не скрытые.

## 6. Проверки и ограничения

- Stage 02: `test_provenance.py` (конфликт двух цен→решение→accepted; evidence presence not truth; observation не становится фактом; accepted требует decision; resolved требует basis; layer separation), `semantic_engine`; 334 passed.
- Stage 03.1: contract `fact-acceptance` v1.1.0/`ingestion` v1.1.0; guard `validate_fact_acceptance` (команда/вход accepted_value) + `validate_accepted_fact_receipt` (запрет stored accepted_value, canonical refs/digest, reader verification); `tests/test_fact_receipt.py` 10 сценариев; mutation M11/M12/M23/M24 killed; PG16.12 T02 receipt/derived view/digest mismatch + T03 claims/contradiction + T09 saved result digest; validator content checks; `prv.accepted_fact`/`prv.completeness_proof` attributes/constraints in logical model.
- Ограничения: 0 сохранённых артефактов в bundle; независимая проверка цитат ограничена; ручные решения/resolved history из legacy manual_review неполны (P-11); внешние ранги источников OPEN; сырые документы/ПДн не публикуются; физические права/retention — Stage 05.


## 7. Stage 03.1 — квитанция без дублирования значения (Defect B)

`prv.accepted_fact` больше не содержит обязательную независимую колонку `accepted_value`. Концептуальный атрибут Stage 02 PRV-010 `accepted_value` сохранён в проекции с пометкой `derived_read_only:not_stored_on_receipt`; при принятии он передаётся как вход операции, а хранимый результат — квитанция с `canonical_target_ref`, `canonical_version_ref`, `predicate`, `value_digest`, `value_type`, `schema_version`, `canonicalization_version`. Каноническая сериализация — UTF-8 JSON с отсортированными ключами и точными типами (bool ≠ int ≠ decimal); SHA-256 проверяется при чтении/получении квитанции. При ретро-исправлении создаётся новая каноническая версия и новая квитанция/ссылка; старая квитанция не изменяется. SQL view `proto.accepted_fact_derived_read` возвращает значение из канонической версии; колонка `accepted_value` в квитанции отсутствует.
