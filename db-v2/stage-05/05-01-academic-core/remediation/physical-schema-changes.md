# Изменения физической схемы и контрактов (0006_remediation)

## 1. Границы миграции

- Добавлена одна forward-only миграция:
  `backend/db_v2/andromeda_db2/migrations/versions/0006_remediation.py` →
  `backend/db_v2/andromeda_db2/sql/0006_remediation.sql`.
- `0001_foundation…0005_publication` **не изменялись** (SQL и migration-файлы закоммичены без
  изменений; product diff содержит только новый 0006 и обновления ORM/env/autogen/tests/docs).
- `downgrade()` для 0006 намеренно запрещён (forward-only); откат — backup/restore или новая
  forward-миграция.

## 2. Изменения DDL

### 2.1 Provenance organization scope (F-17)

Добавлены nullable-колонки `organization_id uuid` (для совместимости upgrade; значения
заполняются backfill и проверяются функциями fail-closed):

`prv.source`, `prv.source_artifact`, `prv.document`, `prv.document_edition`,
`prv.document_fragment`, `prv.observation`, `prv.claim`, `prv.evidence_link`.

Backfill выполняется в owner-транзакции 0006 по однозначным связям canonical→observation,
claim_scope, evidence, quarantine/run. На время backfill временно отключаются 8
immutability-триггеров и **обязательно включаются обратно** до завершения миграции
(проверено `pg_trigger.tgenabled='O'` в evidence). Неоднозначные/неразрешимые legacy-строки
остаются NULL и попадают в отчёт `db2_meta.remediation_0006_report` (fail-closed).

Создана таблица отчёта `db2_meta.remediation_0006_report` (check_name, table_name,
affected_rows, details, recorded_at). Пример фактических строк upgrade-прогона — в
`raw-results/import-migration-evidence.json`.

### 2.2 Publication coverage contract (F-03)

- `pub.release`: `coverage_kind text NOT NULL DEFAULT 'legacy_undeclared'`
  (CHECK `IN ('full','bounded','legacy_undeclared')`), `coverage_criteria jsonb NOT NULL
  DEFAULT '{}'`, `coverage_declared_at timestamptz`.
- `pub.release_validation`: `coverage_kind`, `coverage_criteria`, `coverage_report jsonb`,
  `required_orgs uuid[]`, `evaluated_at timestamptz`.
- `pub.release_activation`: CHECK `release_activation_nonnegative_interval`
  (`deactivated_at IS NULL OR deactivated_at >= activated_at`) добавлен `NOT VALID`
  (старые строки не переписываются; отчёт фиксирует существовавшие нарушения).
- Семантика: новые выпуски по умолчанию `full`; `bounded` требует явные `criteria` и
  `scope_org_ids` (опционально `as_of`); pre-0006 выпуски маркируются `legacy_undeclared`
  и требуют явного переобъявления/перевалидации.

### 2.3 Индексы (F-14 и производительность проверок)

Добавлены:
- `prv.observation_organization_idx (organization_id)`
- `prv.claim_organization_idx (organization_id)`
- `prv.accepted_fact_version_predicate_idx (canonical_target_kind, canonical_version_id, predicate) WHERE status='accepted'`
- `prv.evidence_link_claim_observation_idx (claim_id, observation_id)`
- `prv.claim_observation_idx (observation_id)`
- `prv.accepted_fact_claim_claim_idx (claim_id)`
- `prg.direction_version_entity_idx (entity_id, recorded_at DESC)`
- `prg.education_standard_version_entity_idx (entity_id, recorded_at DESC)`
- `core.joint_agreement_version_entity_idx (entity_id, recorded_at DESC)`

### 2.4 Функции и права

В 0006 добавлены/заменены (основные):
- helper'ы: `prv.deterministic_uuid`, `prv.canonical_owner_orgs`,
  `prv.require_owner_action`, `pub.entry_entity_id`, `pub.entry_owner_orgs`,
  `pub.manifest_content`, `pub.entry_provenance`, `pub.entry_references`;
- publication: `pub.compute_manifest_digest`, `pub.release_required_orgs`,
  `pub._required_full_snapshot`, `pub._manifest_temporal_errors`,
  `pub._collect_manifest_errors`, `pub._collect_coverage_errors`,
  `pub._collect_provenance_errors`, `pub.set_release_coverage`, `pub.create_release`,
  `pub.add_release_entry`, `pub.validate_release`, `pub.activate_release`,
  `pub.retract_release`, `pub._release_payload`, `pub.verify_release`,
  `prg.read_joint_implementation`;
- governance/provenance/identity/core/academic: `gov.create_grant`, `gov.revoke_grant`,
  `gov.capture_lease`, `gov.emit_gate`, `prv.claim_guard`, `prv.accepted_fact_guard`,
  `prv.assert_receipt`, `prv.accept_fact`, `prv.retract_fact`, `prv.record_*`,
  `prv.link_evidence`, `prv.require_provenance`, checked read API (`prv.*_checked`,
  `idn.*_checked`, `idn.resolve_identity_targets_at`), `idn.merge_identity`,
  `idn.unmerge_identity`, `idn.split_identity`, `idn.rename_entity`,
  `idn.register_external_identifier`, `idn.recode_external_identifier`, `core.*`
  (organization/unit/campus/designation/relation/joint agreement), `prg.*`
  (direction/program/profile/implementation/owner/unit/campus/participant/relation/joint
  program/classifier/standard), `cls.*` (taxonomy/version/category).
- Безопасность: финальный блок 0006 отзывает `PUBLIC` на все функции и таблицы/последовательности
  у прикладных ролей; минимальные explicit grants выданы на checked read API и
  `pub.set_release_coverage` (editor); прежние ролевые гранты на заменённые функции сохраняются
  семантикой `CREATE OR REPLACE`; старые unchecked read helpers отозваны
  (`REVOKE EXECUTE`).

## 3. ORM / SQLAlchemy contract (F-13, REFUTED-02)

- SQL-миграции — единственный нормативный DDL-источник: `models/schema-contract.json`
  (`schema_authority=sql_migrations`, `create_all_policy=forbidden_for_deployment`,
  перечень SQL-managed исключений).
- Модели обновлены под новые колонки/типы: provenance `organization_id` в `foundation.py`,
  coverage-колонки в `publication.py`, digest как `CHAR(64)`, identity bigserial →
  `BigInteger` в `identity.py`, исправления в `academic.py`/core models.
- `migrations/autogen.py::include_object` фильтрует SQL-managed reflected constraints/indexes
  и служебные `db2_meta`/alembic-таблицы; подключён в `migrations/env.py`.
- `tests/test_remediation_orm_contract.py` проверяет:
  - совпадение всех 79 таблиц и колонок/типов/nullability с БД;
  - наличие всех ORM PK/FK/selected UNIQUE в `pg_constraint`;
  - отсутствие CheckConstraint в ORM (по контракту SQL-authority);
  - пустой `compare_metadata` diff с include_object;
  - отсутствие вызовов `create_all(` в коде приложения.
- Честная граница: CHECK-ограничения и физические индексы не дублируются в ORM metadata
  (SQL-managed exception), поэтому «полное ORM-представление всей схемы» не заявляется.

## 4. Фактический инвентарь после 0006 (disposable PostgreSQL 16.12)

Из `evidence/schema-inventory.json` / `raw-results/import-migration-evidence.json`:
- Alembic head: `0006_remediation`;
- 79 таблиц, 1 view (`prv.version_catalog`), 170 функций в прикладных схемах (включая
  trigger-функции), 135 индексов, 189 CHECK, 27 UNIQUE, 216 FK;
- для сравнения в аудите baseline: 79 таблиц, 187 CHECK, 126 индексов, 27 UNIQUE, 216 FK
  (новые 2 CHECK/9 индексов — следствие remediation).

## 5. Результаты upgrade 0005→0006 с данными

- `test_remediation_migration_upgrade.py`: PASS (12.27 s). Создана БД на `0005_publication`,
  заполнены organization + provenance + legacy release/manifest entry, выполнен upgrade head.
- Backfill: `prv.observation`, `document_fragment`, `source_artifact`, `document_edition`,
  `document`, `source` — по 1 строке; `unresolved_organization_id` — 0; `claim`/`evidence_link`
  — 0 (в seed отсутствовали).
- Legacy release: `coverage_kind='legacy_undeclared'`, `coverage_criteria={}`;
  `_collect_coverage_errors` возвращает `coverage_undeclared` до явного
  `pub.set_release_coverage`.
- Все 8 immutability-триггеров после миграции включены (`tgenabled='O'`).
- Данные и counts до/после upgrade сохранены; повторный прогон миграций идемпотентен
  (`test_m6_deployment.py`), схема двух чистых БД даёт одинаковый fingerprint.
