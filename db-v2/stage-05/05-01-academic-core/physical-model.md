# Stage 05.1 — физическая модель Andromeda DB 2.0

> Источник: фактическая схема после `alembic upgrade head` (`0005_publication`) на PostgreSQL 16.12
> (`server_version_num = 160012`), изолированная БД `andromeda_db2_test_inventory`.
> Машиночитаемая сводка: [`evidence/physical-inventory-summary.json`](evidence/physical-inventory-summary.json).
> ERD: [`physical-erd.mmd`](physical-erd.mmd). Инвентаризация миграций: [`migration-inventory.csv`](migration-inventory.csv).

## 1. Границы Stage 05.1

В физическую реализацию входят:

- организационное ядро (`core`), академическое ядро (`cls`, `prg`);
- идентичность и разрешение сущностей (`idn`);
- provenance и квитанции принятых фактов (`prv`, `ing`);
- права/сессии/аудит/epoch/emit gate (`gov`);
- публикация: политика, манифест, валидация, активация, отзыв, история, outbox (`pub`).

Вне Stage 05.1 (не создаются в этой поставке, не подменяются фикстурами): приёмная кампания/места/стоимость
(`ADM-*`), учебные планы/дисциплины (`CUR-*`), карьерные рекомендации (`CAR-*`) — следующие этапы 05.2/05.3.
Существующие DB 1.0, backend, frontend и production не изменялись.

## 2. Схемы и объём

| Схема | Назначение | Таблиц | Ключевые объекты |
| --- | --- | ---: | --- |
| `gov` | права, сессии, решения, аудит | 9 | `actor`, `role`, `permission`, `role_permission`, `editorial_decision`, `permission_grant`, `server_session`, `access_epoch`, `access_audit` |
| `ing` | идемпотентность и импорт | 3 | `idempotency_record`, `ingestion_run`, `quarantine_item` |
| `idn` | идентичность и разрешение | 8 | `identity`, `external_identifier`, `identity_match(+evidence)`, `identity_change(+source/target)`, `identity_redirect` |
| `prv` | provenance, temporal-каталог, квитанции | 14 | `source`, `source_artifact`, `document`, `document_edition`, `edition_artifact`, `document_fragment`, `predicate`, `observation`, `claim`, `claim_scope`, `evidence_link`, `accepted_fact`, `accepted_fact_claim`, `accepted_fact_scope` + view `version_catalog` |
| `core` | организации, подразделения, кампусы, отношения, соглашения | 15 | `organization(+version)`, `external_organization(+version)`, `org_unit_type`, `org_unit(+version)`, `campus(+version)`, `campus_organization`, `entity_designation`, `org_relation`, `joint_agreement(+version/participant)` |
| `cls` | таксономии 16/22 | 3 | `taxonomy`, `taxonomy_version`, `taxonomy_category` |
| `prg` | академические программы | 19 | `education_level`, `study_form`, `classifier_entry`, `education_standard(+version)`, `direction(+version)`, `program(+version)`, `program_owner`, `profile(+version)`, `implementation(+version)`, `program_unit`, `implementation_unit`, `implementation_campus`, `implementation_participant`, `program_relation` |
| `pub` | публикация выпусков | 8 | `publication_policy`, `release`, `release_manifest_entry`, `release_manifest_reference`, `release_validation`, `release_activation`, `publication_event`, `outbox_event` |

Итого: **79 base tables + 1 view**, **153 функции** (93 `SECURITY DEFINER`, у всех задан
`search_path = pg_catalog, pg_temp`; 0 функций с `EXECUTE` для `PUBLIC`), **126 индексов**,
**124 триггера**, ограничения: 79 PK, 216 FK, 187 CHECK, 27 UNIQUE, 6 constraint triggers.
Служебные таблицы `db2_meta.environment` и `db2_meta.alembic_version_db2` находятся вне прикладных схем.

## 3. Владение, роли и изоляция

- Все таблицы и view принадлежат `andromeda_db2_owner`.
- Миграции выполняет `andromeda_db2_migrator` (может `SET ROLE andromeda_db2_owner`), прикладные
  login-роли входят в группы `andromeda_db2_importer/editor/reviewer/reader/service`.
- У прикладных групп **0 табличных привилегий** (`SELECT/INSERT/UPDATE/DELETE` отсутствуют), RLS включён
  на всех 79 таблицах (79/79), политик 0 — режим default-deny. Доступ и мутации идут только через
  `SECURITY DEFINER` функции с проверкой server-issued token и шестимерного scope.
- `PUBLIC` не имеет `EXECUTE` ни на одной функции. Внутренние helper-функции (`_resolve_session`,
  `prv.require_provenance`, trigger-функции, `pub._collect_*`) прикладным ролям недоступны.
- `gov.access_epoch` хранит глобальную эпоху (`scope_key='global'`), которая бампается при отзыве/изменении
  grant (не при вставке нового grant) и проверяется в `access_decision`, `capture_lease`, `emit_gate`.
  Это обеспечивает fail-closed отзыв для уже выданных server-сессий и корректную работу многорганизационных
  и совместных сценариев.
- Известный остаточный риск: владелец/суперпользователь может обойти триггеры/RLS; см.
  [`remaining-limitations.md`](remaining-limitations.md).

## 4. Temporal-модель

- Версии канонических сущностей append-only: `*_version` содержат `version_id`, `entity_id`,
  `organization_id`, `valid_from`, `valid_to`, `valid_from_open`, `valid_to_open`, `recorded_at`,
  `supersedes_version_id`, `observation_id`, `decision_id`.
- Полуинтервалы `[valid_from, valid_to)`; явные флаги `valid_from_open`/`valid_to_open` отличают
  «неизвестно/открыто» от бесконечности; комбинации проверяются CHECK/guard-триггерами
  (`open_with_value`, `invalid_interval`).
- `prv.canonical_version_at(kind, entity_id, valid_at, known_at)` разрешает версию с учётом знания и
  возвращает `contradictory/overlapping_accepted_versions` при сохранённом противоречии.
- `prv.version_catalog` — view над version-таблицами владельцев (не отдельное хранилище фактов).
- `recorded_at` фиксирует серверное время записи; окно видимости относительно commit не моделируется
  (см. ограничения).

## 5. Provenance и принятые факты

- Цепочка `source -> source_artifact -> document_edition -> artifact/document_fragment -> observation ->
  claim -> claim_scope/evidence_link`; все ключевые строки имеют `organization_id` и provenance-guard.
- `prv.accepted_fact` — квитанция без хранимого `accepted_value`: хранит canonical target/version, predicate,
  `value_digest`, decision, scope и статус. Триггер `trg_accept_fact_assert` пересчитывает digest по
  фактически сохранённой canonical версии; claim value должен совпадать с canonical value; scope/decision/
  observation проверяются, идемпотентность и конфликт digest отклоняются.
- `ing.idempotency_record` обеспечивает повторяемость импорта и конфликт при другом payload digest;
  `ing.quarantine_item` сохраняет сырой payload и причину карантина.

## 6. Идентичность

- `idn.identity` — корневая идентичность вида `(entity_kind, entity_id)`; слияние задаёт `merged_into`,
  `idn.identity_redirect` хранит исторические переходы.
- `idn.external_identifier` — scoped natural key (`scheme/issuer/organization_scope_id/entity_type/value`)
  с классификацией `new/idempotent/disjoint/reuse/overlap/review` и решением редактора; unknown-период
  не считается открытым.
- `idn.identity_match` разделяет proposed/confirmed/rejected и доказательства; merge/split/unmerge/
  rename/recode выполняются через проверенные функции, фиксируются `identity_change` и lineage,
  обратимы в пределах правил.

## 7. Академическое ядро и организация

- Организация/подразделение/кампус/программа/профиль/реализация имеют стабильный UUID и отдельные
  version-таблицы; официальные коды и наименования хранятся в версиях/назначениях, не являются ID.
- `core.org_relation` — типизированные отношения (`from_kind/from_id`, `to_kind/to_id`), без `parent_id`;
  административное подчинение проверяется на циклы с учётом периода и сериализуется advisory-xact-lock.
- `cls.taxonomy` — две раздельные таксономии (16 и 22), каждая с версиями/категориями; иерархия
  категорий защищена от циклов.
- `prg` хранит явные статусы неизвестности (`known`, `not_stated`, `unverified`, `unknown`, `partial`);
  `program_kind='joint'` требует нескольких владельцев и соглашения/документа; совместная реализация
  требует соглашения и участников; связи программ защищены от циклов.
- Исторические изменения оформляются новыми версиями/назначениями (`entity_designation`,
  `rename_program`, `rename_entity`), идентификатор сущности сохраняется.

## 8. Публикация

- `pub.publication_policy` содержит доверенный seed `academic-core-05.1` v1 с `sealed_digest` и списком
  обязательных компонентов (организация, кампус, подразделение, направление, программа, профиль,
  реализация, владелец, связи подразделений/кампусов, назначения, орготношения, таксономия/категории).
- `pub.release` — черновик/валидированный/активированный/отозванный выпуск; `release_manifest_entry` и
  `release_manifest_reference` неизменяемы после добавления, digest и ссылки вычисляются сервером.
- `pub.release_validation` фиксирует результат проверки (policy digest, manifest digest, closure,
  provenance, полнота обязательных компонентов, digest каждой canonical версии) и неизменяема.
- `pub.release_activation` обеспечивает атомарную активацию: ровно один активный выпуск на
  `(scope_org_id, channel)`, предыдущая активация деактивируется, rollback — новая активация старого
  выпуска; retraction сохраняет содержимое и историю. События пишутся в `publication_event` и
  `outbox_event` в той же транзакции.

## 9. Триггеры и защита неизменяемости

- Immutable/append-only guard-триггеры на canonical версиях, claims/observations, manifest, validation,
  activation, identity_change/redirect/match evidence; удаление/изменение защищённых строк отклоняется.
- Provenance guard проверяет существование observation/decision и принадлежность организации.
- Publication triggers защищают статусные переходы и запрещают менять/удалять manifest/release после
  валидации/активации; активация повторно проверяет digest и актуальность валидации.
- Часть триггеров реализована как deferred constraint triggers для сквозных проверок целостности
  (например, связи программы/реализации/совместного соглашения).

## 10. Ограничения и трассировка

- Подробная матрица соответствия логической модели — [`physical-mapping.csv`](physical-mapping.csv).
- Перечень миграций — [`migration-inventory.csv`](migration-inventory.csv).
- Проверка инвариантов — [`invariant-verification.csv`](invariant-verification.csv).
- Матрица доступа — [`access-matrix.csv`](access-matrix.csv).
- Ограничения и открытые вопросы — [`remaining-limitations.md`](remaining-limitations.md).
