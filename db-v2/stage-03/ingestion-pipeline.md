# Универсальный контур поступления данных

> Компоненты: `ing.ingestion_run`, `ing.idempotency_record` (операционные), `prv.source`, `prv.source_artifact`, `prv.document`, `prv.document_edition`, `prv.document_fragment`, `prv.observation`, `prv.claim`, `prv.evidence_link`, `prv.contradiction`, `prv.resolution_task`, `idn.identity_match`; контракты `contracts/ingestion.json`, `identity-resolution`, `fact-acceptance`; инварианты `INV-PRV-001…006`, `INV-IDN-003`, `INV-TMP-001/003`; гипотезы H14.1 (IMPLEMENT), H14.2 (DEFER), H15.1–H15.3 (REJECT), H13.2 (CONDITIONAL), H19.1/H19.2 (DEFER).

## 1. Предварительная схема и её границы

```
Source → Acquisition → Raw Artifact → Extraction → Observation → Normalization → Entity Resolution → Validation → Review → Canonical Data → Publication
```

Обязательные разделения:
- **Извлечение** (что и где в артефакте) ≠ **интерпретация** (что это значит) ≠ **нормализация** (приведение к типам/справочникам) ≠ **установление идентичности** (какому объекту относится) ≠ **проверка** (инварианты/полнота) ≠ **принятие** (decision/policy) ≠ **публикация** (release/activation).
- Произвольный входной текст не превращается напрямую в канонический факт. LLM/OCR/парсер создают только `prv.observation`/`prv.claim`-кандидаты; результат LLM никогда не доверяется автоматически (H15.x отклонены как гарантия).
- Оригинальное наблюдение сохраняется при ошибке преобразования (`raw_value` verbatim, `extraction_status`, `artifact`), даже если нормализация/идентификация/валидация не удались.

## 2. Этапы: вход/выход/статус/ошибки/повтор/доказательства

| Этап | Вход | Выход | Версия/статус | Допустимые ошибки | Повтор/идемпотентность | Сохранение доказательств | Транзакционная граница |
|---|---|---|---|---|---|---|---|
| Source/Acquisition | URL/API/файл/поток, publisher/source descriptor, adapter_version | `prv.source`/`prv.source_artifact` (sha256, byte_size, content_type, http_status, fetched_at, storage_status), `ing.ingestion_run` received→running→partial/succeeded/failed | adapter_version/input_digest | network/HTTP/source unavailable, checksum mismatch, unsupported format | idempotency_key + canonical payload digest; повтор файла по checksum/provenance key | сырой артефакт сохраняется до extraction; при omitted/privacy/not_captured — явный статус | транзакция регистрации run/artifact; сырьё не теряется при ошибке later |
| Extraction | artifact, adapter/parser/model_version | `prv.observation` (dataset_name, raw_value, extraction_method, observed_at, recorded_at, extraction_status) + document/edition/fragment (locator/availability) | method/adapter version | unsupported_format, extraction_failed, partial_extraction, ambiguous_locator | одинаковый provenance key (publisher, artifact, edition, locator, dataset, method+version, observed_at, value digest) → идемпотентно; другой value → отдельное наблюдение | locator/quote/fragment digest/availability; quote не обязательна при воспроизводимости | run/observation transaction; ошибка → quarantine/review, не canonical |
| Normalization/Interpretation | observation(s), справочники/extension definitions | `prv.claim`-кандидат (subject_ref, predicate из registry, typed value, scope, valid_period, observation_ref, claim_status=candidate) | predicate/type registry version | value_type_mismatch, invalid_scope, unknown_mapping | повтор того же claim по canonical payload digest дедуплицируется; конфликт → отдельный claim/contradiction | claim→observation→evidence link | отдельная транзакция/стадия; не пишет canonical |
| Entity Resolution | claim, scoped external IDs/designations | `idn.identity_match` proposed/confirmed, `idn.identity_change` | candidate/decision | candidate_ambiguous, missing_evidence/decision, cycle | idempotency key; предложенные кандидаты не меняют canonical | evidence/decision refs | транзакция изменения идентичности (см. identity-resolution) |
| Validation | claim+evidence+rule/schema | validated claim / conflict / resolution_task | rule/invariant version | conflict_open, missing_basis, invalid_interval, unknown_required_context | повтор безопасен; результаты не кэшируются как canonical без версии | проверки/основания/причины | в транзакции review/decision |
| Review/Quarantine | failed/unverified/ambiguous/conflict observation/claim | `prv.resolution_task` (open/resolved/dismissed), `prv.contradiction`, редакционные решения/предложения | task status/priority | review_required, quarantined, access_denied | claim/lease задачи; решение идемпотентно | сохраняются сырые observation/artifact + комментарии/решение | отдельная транзакция; очередь не удаляет исходные данные |
| Canonical Data | validated claim + decision/policy | типизированный доменный компонент + `prv.accepted_fact` receipt | decision/version | missing_decision, stale_base_version, duplicate_canonical_target | idempotency key/decision digest; новая версия с supersedes | accepted_fact basis/canonical_target_ref/value_digest | одна транзакция: canonical write + decision/task + receipt + outbox |
| Publication | immutable revisions/миграции | `pub.release` + manifest + activation/publication events | release/manifest digest | validation_failed, manifest_incomplete, stale_base_release | idempotency key/republish digest; событие доставляется once наблюдаемо | manifest entries/content digests | одна транзакция активации + outbox |

## 3. Форматы источников и адаптеры

- Структурированные API/JSON/CSV/Excel: типизированные адаптеры с явной схемой/версией; неизвестные поля/листы → `not_stated`/review, не молчаливое игнорирование. H14.1: структурный парсер на семейство (2 491 строка сверена в исследовании); при удалении селектора строки изолируются в review, без подстановки всей ячейки.
- HTML/PDF/сканы/OCR/текстовые сообщения: адаптеры/OCR с locator (page/table/row/anchor), raw artifact, method/model version; OCR/LLM результат — кандидат; ошибка/неуверенность → quarantine.
- Ручные редакционные изменения: только через `gov.editorial_proposal`/`gov.proposal_revision`/`gov.editorial_decision`, а не прямой SQL; обязательны автор/основание/базовая версия.
- Неизвестные форматы: `unsupported_format`/`extraction_failed` с сохранённым артефактом; добавление нового адаптера — специализированный модуль/версия, не изменение ядра (H14.2 универсальное представление отложено: нет данных о трудозатратах).
- Конфигурация/версия адаптера фиксируется в `ing.ingestion_run`; `authority_level` источника — заявленный ранг, не истина.

## 4. Quarantine / review-контур

- **Quarantine** — состояние/представление над `prv.observation` (extraction_status = failed/not_extracted, partial, unverified) и `prv.document_fragment` (missing/withheld/not_captured), а также `prv.claim` candidate/conflicted с `prv.resolution_task` open. Отдельная физическая таблица не обязательна; ключевое — сырьё сохранено, доступно ограниченно, задача видна.
- **Review** — `prv.resolution_task` (issue_code, subject_ref, candidate_refs, priority, status, summary, decision_ref) + editorial workflow; задача не удаляет наблюдения/claims, решение фиксирует основание; очередь может иметь lease/claim для редакторов (оптимистическая версия).
- Недопустимо: автоматическое принятие/публикация неподтверждённых/неоднозначных данных, удаление исходного наблюдения при ошибке, скрытие missing/withheld как отсутствие данных.

## 5. Идемпотентность и повторная обработка

**Различения:**
- **Повтор команды:** тот же `idempotency_key` + тот же canonical payload digest → replay сохранённого результата, без новых строк/событий.
- **Тот же ключ, изменённый payload:** `idempotency_conflict`; не молчаливый повтор; старая запись остаётся, новая не применяется.
- **Повтор файла:** тот же checksum/артефакт → связывается/распознаётся по provenance key; не создаёт дубль наблюдения/факта; если источник/издатель другой — это другой artifact/наблюдение (не дедуп по hash между издателями).
- **Повтор наблюдения:** одинаковый provenance key (publisher/artifact/edition/locator/dataset/method+version/observed_at/value digest) → идемпотентно; тот же локатор с другим значением → два наблюдения/claim, конфликт сохраняется.
- **Новая версия:** новый `recorded_at`/`supersedes`/version label; старые данные сохраняются.
- **Одинаковое содержимое из другого источника:** разные source/artifact/issuer/edition; evidence links сходятся к claim/факту через решение/политику, если подтверждено.
- **Конфликт:** отдельный claim/contradiction/resolution_task, не перезапись.

**Механизмы:** `ing.idempotency_record` (UNIQUE(scope,key), payload_digest, outcome/result_ref, status, retention); `prv.observation` dedupe key; `pub.release`/`publication` idempotency key+digest; `car.saved_result` token_hash/payload_digest; `gov.proposal_event` UNIQUE(proposal,aggregate_version/idempotency_key). Распределённая exactly-once не обещается: наблюдаемое поведение при повторной доставке — эффект применяется один раз (для outbox — `processed_event`/idempotent handler).

**Безопасное возобновление после частичного сбоя:** сырьё уже сохранено; run/наблюдения с row-level статусами; повторный запуск читает сохранённый артефакт/чекпоинт и не дублирует; ошибочные строки остаются в quarantine; принятие факта — отдельная транзакция после review; незавершённая публикация откатывается целиком (PG prototype T05/T13).

## 6. Проверки и ограничения

- Stage 03 contract `ingestion`; guard `idempotency_decide`; PG prototype T12 (new/replay/conflict), T05/T13 (outbox/rollback), T07 (extension); mutation M12 killed; validator provenance/conceptual checks; negative tests.
- Stage 02: `dedupe_observations` тесты, provenance fixtures; 334 passed.
- Ограничения: в проверенном bundle МГТУ 0 сохранённых артефактов (551 omitted/not captured), 104 пула без evidence bridge, 560 manual_review; старые resolved_by/at/reason неполны; реальные PDF/сканы/OCR ограниченно проверены (H14.1/H15.x); H19.1/H19.2 (стоимость/маршрутизация) DEFER; внешние источники могут быть динамическими/недоступными; T45 открыт.
