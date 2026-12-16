# Контракт конкурентности, идемпотентности, outbox и отзыва доступа

> Stage 03.1. Связанные контракты: `contracts/publication.json`, `contracts/access-revocation.json`, `contracts/identity-resolution.json`, `contracts/ingestion.json`, `contracts/editorial-change.json`. ADR: `ADR/ADR-030-publication-validation-activation.md`, `ADR/ADR-031-access-revocation-epoch.md`, `ADR/ADR-032-identity-concurrency-external-id.md`, `ADR/ADR-033-idempotency-outbox.md`. Проверки: `tests/test_access_revocation.py`, `tests/test_idempotency_outbox.py`, `tests/test_identity_concurrency.py`, `tests/test_publication_lifecycle.py`, `prototypes/pg_smoke_schema.sql`, `prototypes/pg_smoke.py` (PostgreSQL 16.12).

## 1. Общие правила

- Транзакция — единица атомарности наблюдаемого состояния; ошибка откатывает все записи, включая idempotency/outbox/активации/аудит.
- Уникальные ограничения и блокировки сериализуют критические операции; проверка «прочитать → проверить → записать» без блокировки/уникальности запрещена.
- Несколько блокировок берутся в каноническом детерминированном порядке (сортировка ключей), либо используется один serialization point на область; для сложных графов допустим `SERIALIZABLE` с ограниченным retry только при доказанной сериализуемости конфликтов.
- Внешние/длительные операции явно отделены от локальных команд: локальная команда не оставляет «вечно in_progress» при сбое; длительная операция имеет state machine и идемпотентный ключ.
- Ни один контракт не обещает распределённую exactly-once доставку; гарантия — атомарная запись эффекта и маркера обработки в одной БД-транзакции, повторная доставка идемпотентна.

## 2. Публикация (Defect D)

1. `pub.release` хранит immutable content (release_key, scope_org_ref, manifest_digest, source_bundle_digest, supersedes_release_ref, created_at) и конечный автомат `draft -> validated -> archived -> retracted` (также `validated -> retracted`). `active` не является mutable статусом релиза: активность вычисляется из `pub.release_activation`.
2. `pub.release_manifest_entry` изменяется только в `draft`. Триггер проверяет **both OLD and NEW release status** для INSERT/UPDATE/DELETE; перенос строки между draft/validated релизами и DELETE после validation запрещены. `pub.release` DELETE запрещён всегда; после validation запрещено изменение content fields.
3. `pub.release_validation` — append-only запись, привязанная к точному `manifest_digest`, `release_ref`, `validator_version`, `manifest_entry_count`, `required_component_count`, `checks`, `errors`, `validated_at`, `actor_ref`, `decision_ref`, `revoked_at`. `passed` требует пустых errors, полного обязательного состава, замкнутости ссылок и совпадения пересчитанного digest. `failed` записи сохраняются; новая проверка добавляет новую запись/`supersedes_ref`; UPDATE/DELETE запрещены.
4. Активация `activate_release` в одной транзакции:
   - берёт `pg_advisory_xact_lock(hashtextextended('pub:'||channel||':'||scope,0))` (exclusive xact lock);
   - блокирует строку релиза `FOR UPDATE`, проверяет `status=validated`, последнюю `release_validation` для того же digest (`passed`, не revoked), полный обязательный состав/замкнутость ссылок и digest;
   - переводит предыдущую активную активацию `(channel,scope)` в `completed` с `deactivated_at`, вставляет новую `active` с `validation_ref` и `manifest_digest`;
   - пишет `outbox` событие в той же транзакции.
5. Partial unique index `one_active_activation_per_channel_scope` — последний барьер; concurrent activations сериализуются advisory lock и завершаются историей из двух активаций с ровно одной active. Rollback — новая активация предыдущего validated-релиза, не мутация истории.
6. Читатели пинят release/activation на время чтения (repeatable read/release_key) и видят старый или новый выпуск целиком; смешение запрещено.
7. PG16 smoke: T05 (immutability, OLD+NEW bypass attempts, failed validation retained, rollback), T14 (concurrent activation serialized: 2 activations, one active, one completed, outbox 2), T17/T13 rollback.

## 3. Отзыв доступа и emit-gate (Defect E/F)

### 3.1. Модель прав

- Grant активен только при `status=active`, совпадении permission, явном scope по всем измерениям (`organization, module, object, operation, release, data_status`) и `valid_period`, содержащем авторитетное серверное время.
- Каждое измерение scope различает `explicit`, `explicitly_unrestricted`, `not_applicable`, `unknown`, `omitted`. `unknown`/`omitted` в grant или request всегда deny (fail-closed). `unrestricted` покрывает только явный `explicit` запрос, но не omitted/unknown. `not_applicable` совпадает только с явным `not_applicable`.
- `valid_period` — полуоткрытый `[from,to)`, обязателен; будущий, истёкший или unknown период deny. Время берётся из серверного authoritative clock, не из клиентского поля.
- Идентичность актора резолвится только сервером (`source=server_session`): actor_ref/roles/authorization_version сверяются с grant; client-claimed identity игнорируется и не допускается.
- `authorization_version`/`epoch` монотонно растёт при изменении/отзыве grant в той же транзакции; старые версии не дают доступа.

### 3.2. Протокол отзыва и финального emit-gate

- **Вычисление/чтение** может выполняться в repeatable read snapshot и захватывает `lease = {epoch, grant_id}`. Snapshot намеренно может не видеть последующий commit отзыва.
- **Revoke** (`revoke_grant`): `pg_advisory_xact_lock` (exclusive) на ключе epoch `grant:<id>` → блокировка строки grant `FOR UPDATE` → `status=revoked`, `revoked_at/revoked_by`, `authorization_version++`, `access_epoch.epoch++`, audit → commit. Exclusive lock ждёт завершения активных emit-секций (shared lock).
- **Emit gate** (`emit_gate`) для каждого ответа/чанка/экспорта выполняется в **свежей READ COMMITTED транзакции/statement snapshot** (не внутри repeatable-read snapshot; вызов при `transaction_isolation IN ('repeatable read','serializable')` отвергается `stale_snapshot_emit_forbidden`), берёт `pg_advisory_xact_lock_shared` на том же ключе, читает свежие grant/epoch/valid_period, проверяет `status=active`, `epoch=expected`, `authorization_version=expected`, scope/permission/period. Только затем разрешает выдачу/запись чанка/outbox.
- **Порядок гарантий:** если revoke закоммитился раньше, чем gate получил shared lock, gate видит revoked/new epoch и отказывает. Если gate уже держит shared lock (идёт выдача чанка), revoke ждёт его завершения; после commit отзыва новые gate невозможны. In-flight repeatable-read вычисление со старым epoch/revoked grant теряет право выдачи даже если его локальная копия grant выглядит active.
- **Остаточное окно (residual window):** между финальной проверкой/коммитом gate и фактической передачей байтов в сеть/клиенту (socket flush, уже отправленные пакеты) отзыв не может «отозвать» полученные байты. Это окно явно документируется, ограничивается размером чанка и повторной проверкой на каждом чанке/экспорте; для длинных потоков проверка обязательна перед каждым чанком. Не заявляется мгновенный recall уже доставленных данных.
- **Python-модель:** `EpochCoordinator` реализует share/exclusive условия: `revoke` ждёт активные `emit_gate`, `emit_gate` проверяет свежий grant/epoch и запускает `emit_fn` под shared-секцией; после revoke lease отклоняется. Тесты: matrix 14 сценариев, stale epoch, revoked, блокировка revoke на in-flight emit.
- **PG16 smoke:** T08 (RLS allow=1, expired/future/unknown/omitted deny, not_applicable/unrestricted semantics, repeatable-read gate forbidden, revoke epoch=2, post-revoke RLS=0 и gate denied:revoked), T17 (revoke ждёт in-flight shared emit lock, elapsed >= 0.7с, post-revoke gate denied).

## 4. Идемпотентность и outbox

### 4.1. Локальные команды (простая атомарная модель)

Одна транзакция: бизнес-эффект + результат + строка идемпотентности. Реализация через `INSERT ... ON CONFLICT (scope,key) DO NOTHING RETURNING` + эффект в той же транзакции; при конфликте competing transaction либо закоммитил (тогда replay/conflict по digest), либо откатился (тогда insert проходит). Rollback убирает и эффект, и строку резервирования. Уникальный ключ `(scope,key)` сериализует гонку; `SELECT FOR UPDATE` перед INSERT не используется.

### 4.2. Длинные/внешние операции

State machine: `received → in_progress → completed | failed_retryable | failed_terminal | conflict`; `failed_retryable → in_progress | failed_terminal`; `failed_terminal`/`conflict`/`completed` терминальны (кроме replay completed). Payload digest неизменяем; запрещённые переходы отвергаются. Применяется только к операциям, где нельзя держать одну короткую транзакцию (внешние вызовы/долгая обработка).

### 4.3. Outbox

`apply_outbox_event`: в одной транзакции проверяет событие, выполняет эффект (запись в `outbox_effect`/доменный результат) и вставляет `processed_event(event_id, effect_ref)`. `processed_event` имеет FK/проверку на эффект; «помечено обработано без эффекта» запрещено. Повторная доставка возвращает `duplicate` без второго эффекта. Ошибка эффекта откатывает обе записи. PG16 T13 и Python 11 сценариев.

## 5. Идентичность и внешние идентификаторы

### 5.1. Критические изменения идентичности

- Merge/split/unmerge/rename/recode/transfer выполняются в транзакции; перед проверкой циклов/линейности берётся serialization lock на область идентичности (`pg_advisory_xact_lock` в прототипе; в реализации допустим канонический порядок блокировок по отсортированным ключам группы или SERIALIZABLE+retry). Проверка цикла выполняется **после** блокировки, в той же транзакции; иначе два встречных merge A→B и B→A проходят check-then-act гонку.
- PG16 T15: два встречных merge в параллельных сессиях — ровно один applied, второй rejected (`identity_cycle`/`already_merged`), ровно один merged object, циклов нет. Python `IdentityMutationCoordinator` аналогично сериализует потоки.
- Unmerge восстанавливает поглощённый снимок, не перезаписывая последующие правки target; split создаёт новые ID; исходные ID сохраняются.

### 5.2. Внешние scoped идентификаторы и пересечения периодов

`idn.external_identifier` не использует один UNIQUE по периоду. Scoped natural key `(scheme, issuer, entity_type, value, organization_scope)` + проверка периода/классификация:
- `new_scope` — новый ключ;
- `idempotent_duplicate` — тот же id+digest или тот же период+content_digest; replay, не новая строка;
- `disjoint_new` — непересекающийся период того же canonical entity;
- `reuse_after_period` — непересекающийся период другого entity: создаётся новое наблюдение/кандидат, auto-merge запрещён;
- `overlap_conflict` / `overlap_different_entity_conflict` — пересечение периода без редакционного решения отвергается;
- `review_required_unknown_period` — unknown-граница не позволяет доказать disjoint/overlap → review;
- `editorial_overlap_allowed` — только при явном `editorial_overlap` решении с `decision_ref` (актор/обоснование в решении).

PG16 T01 и Python `test_identity_concurrency.py`. Порядок вставки не решает конфликт.

## 6. Проверки и ограничения

- Python guard-тесты: 143+ passed; mutation 35/35 killed (15 новых M21-M35); classifier `mutation-classification.csv`.
- PG16.12 prototype: 18/18 checks, including concurrency checks T14/T15/T16/T17 with parallel psql sessions.
- Ограничения: физические блокировки/Retry/connection pool/таймауты, производительность под нагрузкой, WAL/репликация, distributed outbox delivery, реальные внешние IdP/сеть — Stage 04/05. Residual network window после финального emit gate остаётся и не скрывается. Production не затрагивался.
