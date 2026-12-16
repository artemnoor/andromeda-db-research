# Модель выпуска и публикации

> Компоненты: `pub.release` (PUB-001), `pub.release_manifest_entry`, `pub.release_activation` (PUB-002), `pub.publication_event` (PUB-003), `gov.editorial_decision`, `prv.accepted_fact`; контракты `contracts/publication.json`, `projection-rebuild`, `recovery`; инварианты `INV-PUB-001/002`, `INV-GOV-001`, `INV-TMP-001/003`, `INV-UNC-002`, `INV-REF-001`; гипотезы H04.2, H09.2, H09.3, H11.2 (IMPLEMENT), H18.1/H18.2 (IMPLEMENT), H17.1 (REJECT); ADR-015, ADR-019, ADR-025.

## 1. Сравнение моделей выпуска

| Модель | Воспроизводимость | Стоимость изменения одного вуза | Риск смешения | Аудит/откат | Вердикт |
|---|---|---|---|---|---|
| Полный глобальный снимок БД | высокая | копирование всех данных/вузов | средний | простой, но дорогой | не как обязательный механизм (H09.3: не копировать всю БД при изменении одного университета) |
| Release_id на строках без манифеста | средняя | умеренная | высокий (частичные строки/нет состава) | слабый | отклонено (P-01 57/67 таблиц без guard; нет полного manifest) |
| **Локальные неизменяемые ревизии + глобальный манифест (entries/digest) + атомарная активация + события** | высокая (digest/sorted entries) | только изменённые локальные наборы/общие агрегаты | низкий (pin release, one active) | полный (история активаций, rollback новой активацией, outbox) | **принято** (ADR-019) |
| Инкрементальные изменения как события без снимков | высокая при полном логе | низкая | средний/сложный replay | зависит от событий | используется как event log/outbox + manifest; не единственный источник published state |
| Событийная реконструкция всего | высокая | высокая сложность | высокий | сложный | отклонено как всеобщий; selective events/checkpoints |

## 2. `pub.release` и манифест

- `pub.release`: `id`, `release_key` UNIQUE, `scope_org_ref`, `created_at`, `activated_at` (nullable до активации), `manifest_digest` (SHA-256 над отсортированными entries), `source_bundle_digest` (optional), `status` draft/validated/active/archived/retracted.
- `pub.release_manifest_entry`: `release_ref`, `component_id` (логический компонент), `row_version_ref` (конкретная неизменяемая строка/версия), `scope_org_ref`, `content_digest`, `schema/reference versions (dictionary/taxonomy/rule/algo)`, `mandatory`. UNIQUE(release, component, row_version_ref, scope_org). Entry immutable once release validated/active; manifest digest пересчитываем и детерминирован; missing mandatory component blocks validation/activation.
- **Что входит в выпуск:** принятые канонические строки/версии/утверждения/факты (квитанции accepted_fact + canonical targets), словари/таксономии/версии правил/алгоритмов, необходимые provenance-ссылки/доступность (не обязательно сами сырые приватные артефакты), публичные/организационные наборы по `publication_policy`. **Что не входит автоматически:** сырые приватные документы/ПДн, персональные попытки/сохранённые результаты (personal_minimized), аналитические события/показатели (analytics_not_release), операционные runs/idempotency, производные проекции/векторы (derived_not_canonical; пересобираются под release), deferred EVT. Это различает данные с независимым жизненным циклом.
- **Локальные ревизии:** каждая организация имеет неизменяемые версии/ревизии своих наборов (организация/подразделения/программы/планы/приёмные данные/структуры). Новый глобальный release ссылается на новые строки изменившегося вуза + прежние immutable-версии остальных; общие агрегаты пересчитываются по зависимостям (H09.3: 500 изменений × 100 вузов — только 1 локальный набор + 3/14 общих агрегатов обновлялись; совпадение с полным расчётом). Полная копия данных всех вузов не требуется.

## 3. Проверка выпуска (pre-release validation)

Перед статусом validated/активацией проверяются:
- полнота обязательных компонентов/областей и ссылочная целостность в пределах release (mandatory rows/versions immutable, FK/composite refs, no missing endpoints);
- графовые ограничения (отсутствие циклов административного подчинения/identity merge, допустимые концы связей; H02.2 — 20 перестановок дают тот же хеш, причины локализованы);
- происхождение/принятие (accepted facts have basis/decision; evidence bridge or explicit allowed gap; no raw draft becomes accepted);
- классификация: `needs_review` не попадает как approved; решения о review присутствуют;
- отсутствие недопустимых конфликтов/неразрешённых обязательных противоречий; допустимые gaps фиксируются;
- версии схем/справочников/таксономий/правил/алгоритмов согласованы; manifest_digest проверен;
- права/область организации согласованы; отсутствие смешения кампаний/периодов в одном агрегате.
Провал проверки → release остаётся draft/rejected, active не меняется; локальные ревизии/черновики сохраняются.

## 4. Активация, отзыв, возврат

- **`pub.release_activation`:** `release_ref`, `channel`, `scope`, `status active/completed/cancelled`, `activated_at`, `deactivated_at`, `actor_ref`, `reason`. Partial unique index `one_active_activation_per_channel_scope` WHERE status='active' гарантирует ровно один активный выпуск на канал/область. Активация другой release в той же области завершает предыдущую (`status=completed`, `deactivated_at`) без удаления; история активаций сохраняется.
- **Атомарность:** одна транзакция: проверка release validated + manifest non-empty, блокировка/сериализация активаций (advisory xact lock/row lock), завершение предыдущей активации, вставка новой активной, запись `pub.publication_event`/outbox в той же транзакции; при ошибке всё откатывается, active не меняется (PG prototype T05/T13). Читатели фиксируют release на всё чтение (pinned release/repeatable read); видят R1 целиком или R2 целиком, не смесь.
- **Отзыв:** `pub.publication_event` published/retracted с `retracted_at`, `retraction_reason`, `decision_ref`, `published_by_ref`; отзыв не удаляет историю/строки; release может быть retracted/archived.
- **Возврат к предыдущему выпуску:** новая активация предыдущего validated/сохранённого immutable release; предыдущий активный завершается; никакой мутации manifest; история активаций растёт; digest предыдущего совпадает с исходным (PG prototype rollback R1 после R2). Контролируемый rollback также требует прав/решения/причины.
- **События и outbox:** `pub.publication_event`/outbox в той же транзакции, что изменение состояния; обработчики идемпотентны (`processed_event`/event_id unique); повторная доставка/повтор события не дублирует эффект (H09.2; PG prototype outbox applied/duplicate; без распределённого брокера).

## 5. Воспроизводимость и отказы

- **Воспроизведение выпуска:** manifest entries + content digests + immutable rows/revisions + source_bundle_digest/артефакты позволяют пересобрать/проверить выпуск; повторная сборка того же пакета даёт тот же состав и 0 дублей (H11.2; Stage04 должен повторить на целевом объёме).
- **Сбой в процессе публикации:** транзакционный откат; предыдущий active остаётся; недописанные manifest/activation/outbox отсутствуют; повтор идемпотентен; частично опубликованный выпуск невозможен.
- **Производные:** после активации release-bound проекции/поисковые документы/векторы пересобираются/инвалидируются по контракту `projection-rebuild`; старые помечаются stale и не выдаются; отзыв прав/выпуска исключает данные немедленно.
- **Восстановление:** backup+WAL, artifact archive, manifest digest verification, derived rebuild — `recovery-model.md`; RPO/RTO предварительные, не подтверждённые.

## 6. Проверки и ограничения

- PG prototype: immutable validated release/manifest (UPDATE digest/insert entry rejected); one active activation; draft activation rejected; rollback new activation; history retained; outbox 3 + duplicate event applied once; failed activation+outbox transaction rollback; T11 projection freshness/auth; all smoke checks (see `raw-results/prototypes/pg-smoke-results.json`).
- Guard tests: `validate_release_activation` / projection freshness / extension; mutation M17/M18 killed; contract `publication`; validator publication policy derived/deferred/manifest; negative tests.
- Stage 02/исследование: H04.2 (0–9 events per snapshot, 100/100 states), H09.2 (3 deliveries once), H09.3 (500 changes 100 unis), H11.2 (5.00–5.13s rebuild, same answers, 0 duplicates), H10.2 (0/100 closed answers after revoke, 99.5% p95 improvement constant rights). 
- Ограничения: P-01 физические triggers/права для всех release-scoped компонентов — Stage 05; production backup/parity/PITR не проверялись; S15/S16 длительные окна открыты; полный manifest для исторических releases требует реконструкции (может быть неполным); H17.1 статическая проекция отклонена; внешние клиенты могут смешивать данные вне API; S17 стоимость/тарифы открыты.


## 7. Stage 03.1 — разделение содержания, валидации и активации (Defect D1–D4)

Нормативно поверх §2–5: `pub.release` хранит immutable content и конечный автомат `draft → validated → archived → retracted` (также `validated → retracted`); `active` не является mutable статусом релиза и вычисляется из `pub.release_activation`. Отдельная append-only запись `pub.release_validation` привязана к `release_ref + manifest_digest` (`validation_status passed/failed/revoked`, validator_version, manifest_entry_count, required_component_count, checks, errors, validated_at, actor_ref, decision_ref, revoked_at, supersedes_ref); failed/revoked сохраняются, passed требует пустых errors/полного обязательного состава/замкнутости ссылок/совпадения пересчитанного digest. Манифест изменяется только в draft; триггеры проверяют OLD и NEW status для INSERT/UPDATE/DELETE, запрещают перенос между релизами и DELETE после validation; release DELETE запрещён, content после validation неизменяем. Активация сериализуется exclusive `pg_advisory_xact_lock` на channel+scope, проверяет последнюю passed-валидацию точного digest, полный обязательный состав и closure, завершает предыдущую активацию, вставляет active с `validation_ref`/`manifest_digest` и outbox-событие в одной транзакции. Rollback — новая активация validated-релиза, история сохраняется. Детали: `concurrency-contract.md`, `ADR/ADR-030-publication-validation-activation.md`, `tests/test_publication_lifecycle.py`, PG16 T05/T14/T17.
