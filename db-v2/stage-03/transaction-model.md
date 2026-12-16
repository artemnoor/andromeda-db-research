# Транзакционная согласованность и атомарные операции

> Контракты: `contracts/editorial-change.json`, `publication.json`, `fact-acceptance.json`, `identity-resolution.json`, `ingestion.json`, `seat-aggregation.json`, `requirement-evaluation.json`, `projection-rebuild.json`, `access-revocation.json`, `extension-registration.json`; инварианты `INV-GOV-001`, `INV-PUB-001/002`, `INV-IDN-002`, `INV-PRV-004`, `INV-TMP-002`, `INV-REF-001`; гипотезы H08.1/H08.2/H09.2/H09.3/H03.1; PG prototype T05/T10/T13.

## 1. Модель транзакций

Единый PostgreSQL, модульный backend: логические модули разделяют транзакционные границы через контракты, а не распределённые транзакции. Распределённый брокер сообщений не вводится; для доставки событий используется transactional outbox в той же БД и идемпотентные обработчики. Атомарность между независимыми внешними системами не обещается: наблюдаемое поведение задаётся контрактом (повтор/идемпотентность/компенсация/очередь).

| Механизм | Где применяется | Зачем | Ограничения |
|---|---|---|---|
| Оптимистическая проверка версии/CAS | `gov.editorial_proposal`/`proposal_revision`, target versions, `car.recommendation`/saved result status, расширения | H08.1: 8 авторов/разные записи; stale отклоняется; нет потерянных обновлений | Высокая конкуренция → конфликты/rebase (S19); не заменяет уникальные ограничения |
| Версии редакционных объектов | proposal/revision/decision; entity versions; `supersedes_ref` | аудит, before/after, ретро-исправления, rollback решения | объём истории; retention |
| Блокировки | `pg_advisory_xact_lock`/row lock на publication lock/active pointer; графовые проверки admin subordination/merge cycle; сериализация активаций | атомарная публикация, отсутствие двух active, циклы при конкурентной записи | не глобальная блокировка; H08.2 (сериализация по группе) DEFER |
| Transactional outbox | `pub.release_activation` → `pub.publication_event`/outbox; изменения канонических фактов → события проекций | H09.2: событие и состояние в одной транзакции; доставка после commit; ретраи | Очистка/retention outbox; обработчик должен быть идемпотентным (processed_event/event_id unique) |
| Идемпотентные обработчики | ingestion, editorial, publication, projections, saved results | повтор команды/события не дублирует эффект; `idempotency_conflict` при ином payload | exactly-once распределённо не гарантируется; наблюдаемое once |
| Уникальные ограничения/частичные индексы | idempotency (scope,key), one active activation per channel/scope, scoped external ID, taxonomy/version/code, document issuer/series/number, token_hash, proposal version/event | структурная защита от дублей/гонок | требуют корректной области; NULL-семантика проверяется |
| Транзакционные проверки графа/бизнес-правил | орг. цикл, joint agreement, requirement tree, tag/identity cycle, seat relation validation | целостность инвариантов, которые нельзя выразить простым CHECK | сериализация конкурирующих операций; сложность запросов; Stage 04 нагрузка |

## 2. Критические операции: предусловия/изменения/инварианты/границы/конкуренция/сбой/повтор/наблюдаемость

| Операция | Предусловия | Изменения | Инварианты | Транзакционная граница | Конкуренция | Сбой | Повтор | Наблюдаемое состояние для читателей |
|---|---|---|---|---|---|---|---|---|
| Импорт/приём | source/artifact checksum, adapter version, idempotency key+payload digest | source_artifact/document/edition/observation/claim candidates; run status | INV-PRV-003/005, INV-IDN-003 | одна команда/артефакт + наблюдения/кандидаты; не canonical | уникальный idempotency key; attachment к source; конкурентные run разные source | сырьё сохранено, run partial/failed, partial rows/quarantine; повтор безопасен | same key+digest replay; different digest conflict | видны только зафиксированные наблюдения/кандидаты; canonical не меняется автоматически (APR-03) |
| Изменение факта/принятие | claim_refs≥1, evidence/decision/policy, scope/period, target version | типизированный canonical row/version + accepted_fact receipt + conflict/task status + outbox | INV-PRV-001/003/004, INV-TMP-002, INV-REF-001 | всё в одной транзакции; canonical write + decision + receipt + outbox | блокировка/версия target; конфликтующие решения сериализуются; stale отклоняется | откат всего; claims/conflict сохраняются; active release не меняется | idempotency decision/claim digest; new version для изменения | читатель видит старую версию/accepted до commit; после commit — новую версию; история сохранена |
| Подтверждение соответствия/identity merge/split/unmerge | evidence+decision, типы/IDs, нет self/cycle/already merged; base version | idn.identity_match/change, snapshots before/after, lineage, relation snapshots | INV-IDN-001/002/003, INV-ORG-002, INV-PRG-005 | одна транзакция на изменение группы | блокировка/сериализация identity group; cycle check в той же транзакции; H08.2 open | откат; исходные ID/связи не удалены/не изменены | idempotency key/change_id; повтор отклоняется | lineage/redirect видны только после commit; старые ID остаются разрешимыми |
| Разрешение конфликта | contradiction open, ≥2 claims, decision/rule/rationale | contradiction status, decision, accepted_fact receipt, canonical row/version | INV-PRV-004/006, INV-TMP-002 | решение + принятие + receipt + outbox атомарно | конкурирующие решения по conflict: version/row lock; проигравшее отклоняется/сохраняется | откат; conflict остаётся open; claims сохранены | idempotency decision digest | до commit conflict открыт/старое значение; после — выбранное значение + история |
| Создание выпуска/публикация | validated manifest entries/immutable rows/accepted; pre-release checks; actor publisher grant; base release expected | pub.release + manifest entries; activation/pointer switch; publication_event/outbox | INV-PUB-001/002, INV-GOV-001, INV-REF-001 | одна транзакция: validate/manifest/activation/outbox; advisory lock + row lock | сериализация активаций; unique active; stale base rejected; читатели pinned release | полный откат; active release прежний; нет partial manifest/outbox | idempotency command key+manifest digest; republish same bundle no duplicates | R1 целиком или R2 целиком; один active на channel/scope; история активаций |
| Отзыв доступа | grant active, revoke actor authorized, reason | grant status revoked/revoked_at, authorization_version bump, audit; invalidation signal | INV-GOV-002, INV-CAR-002 | grant update + version bump + audit в одной транзакции; распространение на проекции/поиск/кеш | row lock на grant/scope; читатель проверяет authorization_version/статус; кеш инвалидируется | откат; доступ не меняется; после commit немедленный deny | idempotent revoke (already revoked) | после commit ни один запрос/проекция/поиск/экспорт не выдаёт защищённые данные |
| Пересчёт производного | source version/digests, algorithm version, auth_version; no canonical writes | derived snapshot/document/embedding/metric + status/version; atomic swap | INV-UNC-002, INV-GOV-002, INV-REF-001 | staging build/versioned output + atomic publish pointer; readers pinned | advisory lock per projection/scope; stale old не выдаётся; rebuild serialized | старый complete projection остаётся/или отказ; partial swap невозможен; derived не источник истины | idempotent same source+algo+auth version; новый digest → новая версия | только fresh matching source/auth; иначе stale/refusal; rebuild after restore |
| Регистрация расширения | approved decision, semantics/type/scope/version; admin permission | extension_definition/vocabulary version + typed values/relations | INV-EXT-001/002, INV-REF-001 | approval/version creation атомарно; unique key/version | row lock/optimistic version; published immutable | откат; неутверждённое/несозданное; старые ссылки не затронуты | idempotent same key/version/payload; conflict different payload | новые значения/версии видны после commit; старые ссылки pinned |
| Восстановление | backup/WAL/archive, manifest digests, isolated env, service disabled | restore DB/artifacts/derived, validate, activate safely | INV-PUB-001/002, INV-TMP-002, INV-PRV-005, INV-GOV-002 | один координатор; сервис не открыт до validation; derived rebuild отдельно | no concurrent writers; single recovery lock | частичное восстановление не выдаётся; старый env/read-only сохраняется; ошибки в отчёт | повтор restore/rebuild безопасен; audit log | после открытия: проверенный согласованный выпуск/история; missing artifacts явны; stale projections не выдаются |

## 3. Сценарии конкурентных операций и отказов для Stage 04

- **SC-16** параллельное редактирование: 2+ (до 5, S19) редакторов с одной базовой версией → ровно 1 применяется, остальные stale/conflict, без потери предложений.
- **SC-17** устаревшее предложение против нового release → отклонено/rebase.
- **SC-18** публикация во время чтения (pinned release) → читатель видит один выпуск целиком.
- **SC-19** сбой публикации/активации → откат, active прежний, нет partial manifest/outbox (PG T13).
- **SC-20** повтор события/outbox 3× → эффект один раз (PG T05 outbox applied/duplicate).
- **SC-05** повтор импорта same key/digest → replay, different payload → conflict (PG T12).
- **SC-22** отзыв доступа → немедленный deny на API/view/search/cache/export (PG T08 RLS; Stage04 100 queries).
- **SC-21/23** устаревшая проекция/вектор → stale/refusal (PG T11).
- **SC-07/08** ретро/будущее изменение → bitemporal ответы по known_at/valid (PG T02).
- **SC-24** изменение одного вуза → только его локальный набор + зависимые общие агрегаты в manifest (Stage04 100 unis).
- **SC-25** rollback → новая активация, история сохранена (PG T05).

## 4. Проверки и ограничения

- PG prototype: T05/T10/T13/T12/T11/T07/T08 shown pass (see raw-results).
- Guard tests: CAS/stale, idempotency, revocation, release activation/freshness; mutation M12/M13/M14/M17/M18 killed.
- Ограничения: PG smoke — не конкурентный многопользовательский/нагрузочный тест; распределённая согласованность/внешние системы не обещаются; H08.2 DEFER; S19/H21 open; физические блокировки/индексы/транзакционные уровни для Stage 05; production not tested.


## 5. Stage 03.1 — атомарная идемпотентность, outbox и блокировки

- **Локальные команды:** бизнес-эффект + результат + idempotency-строка фиксируются в одной транзакции; реализация — `INSERT … ON CONFLICT (scope,key) DO NOTHING RETURNING` + эффект в той же транзакции (без SELECT-FOR-UPDATE-then-INSERT). Unique constraint сериализует гонку: победитель коммитит эффект, соперник ждёт и получает replay при том же payload digest или conflict при другом; rollback удаляет и эффект, и резервирование. Незавершённая запись не возвращается как replay с пустым результатом.
- **Длительные/внешние операции:** state machine `received → in_progress → completed | failed_retryable | failed_terminal | conflict`; retryable может вернуться в in_progress, terminal/conflict/completed — нет; payload digest неизменяем; запрещённые переходы отвергаются.
- **Outbox:** эффект (`outbox_effect`/доменный результат) и `processed_event(event_id,effect_ref)` пишутся в одной транзакции; processed без effect запрещён FK/проверкой; повторная доставка возвращает duplicate без второго эффекта; ошибка эффекта откатывает обе записи. Распределённое exactly-once не обещается — at-least-once доставка + идемпотентный обработчик.
- **Блокировки:** публикация — exclusive advisory xact lock channel+scope; идентичность — advisory xact lock/canonical sorted lock order/SERIALIZABLE+retry; отзыв/emit — exclusive/shared epoch lock `grant:<id>`; выходные данные/поиск/экспорт проверяют свежий gate. Несколько блокировок — в детерминированном порядке. Детали: `concurrency-contract.md`, `ADR/ADR-033-idempotency-outbox.md`, `tests/test_idempotency_outbox.py` (11 сценариев), PG16 T12/T13/T16.
