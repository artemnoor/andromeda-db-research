# ANDROMEDA DB 2.0 — Stage 05.1.1 Independent Re-Audit

**Дата:** 2026-12-17  
**Объект:** исправленная физическая реализация Stage 05.1 (`backend/db_v2/`)  
**Целевая СУБД:** PostgreSQL 16.12 (`server_version_num = 160012`), Python 3.11.9, SQLAlchemy 2.0.36, Alembic 1.14.0, psycopg 3.3.4, pytest 8.3.4  
**Границы:** изолированный одноразовый PostgreSQL (loopback), синтетические fixtures и разрешённый публичный pinned-срез МГТУ (`70d780f3d0c59f3ca2b6b8428136d039af93cfd7`); production не опрашивался; product-реализация не изменялась; Stage 05.2 не начинался.

## 1. Проверенные версии и входной контроль

| Параметр | Значение |
| --- | --- |
| Product `artemnoor/andromeda`, ветка `db-v2/physical-implementation` | `91ea1b6bb0a4df5ab4060fc0755f631302c85037` |
| Первоначальная реализация | `8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a` |
| Research `artemnoor/andromeda-db-research` (база re-audit) | `69530c7ea92b43dd23d1712ee0dcd809e3e03231` |
| Первоначальный независимый аудит | `8b179039ef55f6ce20a91ba5f6bb8393d03c1093` |
| Diff remediation `8d1da8f..91ea1b6` | 30 файлов, `+9564 / -51`; только `backend/db_v2/**` и `.gitattributes` (LF-атрибуты для taxonomy/discipline) |
| Миграции `0001_foundation…0005_publication` | SQL и migration-файлы побайтно неизменны (blob SHA совпадают до/после) |
| Новая миграция | `0006_remediation` (SQL + Alembic, forward-only) |
| Clean deploy 6 миграций | rc=0; повторный `alembic upgrade head` rc=0; единственный head `0006_remediation` |
| Target guard (`deploy_isolated.py`) | отклоняет production environment, non-loopback host, некорректное имя БД |
| Schema fingerprint | clean deploy == template == upgrade 0005→0006 (tables/columns/constraints/indexes/functions/triggers/RLS) |

Фактический инвентарь после 0006 (`raw-results/input-control.json`): 8 прикладных схем, **79 таблиц + 1 view**, **170 функций**, из них **102 SECURITY DEFINER** (0 без безопасного `search_path = pg_catalog, pg_temp`), **79/79 RLS enabled** (FORCE RLS 0; default-deny через отсутствие policies и table/column/sequence-грантов у прикладных ролей), **0 PUBLIC EXECUTE**, **0 привилегий прикладных ролей** на таблицы/колонки/последовательности, владелец объектов `andromeda_db2_owner`, 79 PK / 216 FK / 189 CHECK / 27 UNIQUE / 135 индексов, 8/8 provenance immutability-триггеров включены (`tgenabled='O'`), 8 колонок `organization_id` в provenance, 3 coverage-колонки в `pub.release`, таблица `db2_meta.remediation_0006_report` присутствует. Старые unchecked read helpers отозваны, checked read API и `pub.set_release_coverage` выданы только предусмотренным ролям.

**Независимый прогон 43 продуктовых тестов** на чистом клоне `91ea1b6…`: **43 passed / 0 failed / 0 skipped** за **408.98 s** (3 non-failing library warnings; `raw-results/product43-pytest.txt`). Опубликованный журнал не использовался как замена собственному прогону.

## 2. Независимый набор повторной приёмки

Создан отдельный набор `reproduction-tests/` (19 тестов, не изменяющий старые тесты исходного аудита):
- `test_reaudit_publication.py` — F-01, F-02, F-03, F-04, F-18 + NF-01/02/03;
- `test_reaudit_security.py` — F-05, F-06, F-07, F-15, F-17 + NF-06/07;
- `test_reaudit_concurrency.py` — F-08, F-09, F-16 + NF-08;
- `test_reaudit_import_orm.py` — F-10, F-11, F-12, F-13, F-19;
- `test_reaudit_migration_upgrade.py` — полный upgrade 0005→0006 (BMSTU + 5 состояний legacy-выпусков + ambiguous provenance + quarantine);
- `scripts/input_control.py`, `scripts/provenance_audit.py`, `scripts/benchmark_reaudit.py` — входной контроль, provenance-аудит и компактный benchmark.

Все fixtures создают обязательные `prv.record_claim` / `prv.link_evidence` / `prv.accept_fact` через публичные SQL API (реестр `prv.predicate` читается из БД); позитивные сценарии доходят до реальных validate/activate/read/verify/revoke/emit операций.

**Результат независимого набора:** `19 passed / 0 failed / 0 skipped` (см. `raw-results/re-audit-pytest.txt`). Тесты-характеризации NF-* фиксируют подтверждённое текущее дефектное поведение и не выдаются за нормативный PASS.

Дополнительно запущен неизменённый исторический набор исходного аудита (`8b179039…`, 17 тестов) против remediated product: `16 failed / 1 passed` (`raw-results/historical-audit17-summary.txt`). Это ожидаемо: тесты исходного аудита проверяли наличие старых дефектов и старую схему публикации; они не изменялись и не используются как критерий приёмки исправленной реализации.

## 3. Статусы 26 зарегистрированных находок

| Статус | Количество | Находки |
| --- | ---: | --- |
| VERIFIED_FIXED | 15 | F-01, F-02, F-04, F-06, F-07, F-08, F-09, F-10, F-11, F-12, F-13, F-14, F-16, F-18, F-19 |
| PARTIALLY_FIXED | 4 | F-03, F-05, F-15, F-17 |
| REFUTED | 2 | REFUTED-01, REFUTED-02 |
| ACCEPTED_LIMITATION | 3 | KL-01, KL-02, KL-03 |
| BLOCKED | 2 | BLOCKED-01, BLOCKED-02 |

Полная таблица с доказательствами — `findings-verification.csv`.

### Ключевые подтверждения исправлений

- **F-01/F-02/F-04/F-18:** все 17 семейств foreign-компонентов отклоняются на `add_release_entry` (`permission_denied`/`scope_denied`), манифест остаётся пустым; положительный full-выпуск A проходит. Для смешанного A+B манифеста `release_required_orgs={A,B}`, A-only токены отклоняются на validate/activate/retract/read/read_active/read_release_at/verify/emit_gate; A+B reader проходит. `entry_references(joint_agreement)` дедуплицирован, joint-манифест (программа/профиль/реализация/соглашение/владельцы) проходит validate/activate/read. `read_joint_implementation` требует read на C после вступления C в соглашение.
- **F-06/F-07/F-17:** A-администратор не может выдать/отозвать grant в B, unrestricted/role grants и reject decision отклоняются; contradictory/failed/foreign receipts, predicate mismatch и reject decision отклоняются, положительная квитанция и checked read API работают, unchecked helpers недоступны прикладным ролям; все 8 provenance-таблиц заполняют `organization_id`, cross-org reuse и failed observation отклоняются.
- **F-08/F-09/F-16:** таймстемпы активации вычисляются после advisory lock (R1 после R2 имеет `activated_at > R2`, интервал R2 неотрицателен, `read_release_at(mid)=R2`); in-flight revoke блокирует activation и retract; validate с тем же ключом после изменения манифеста даёт `idempotency_conflict`; same-key concurrent activation идемпотентна; rollback/retry не оставляют следов; unmerge использует `effective_at` и сохраняет последующие правки target; revoke unrestricted grant сериализуется на global lock с emit_gate, `capture_lease` проверяет организацию, repeatable-read emit отклоняется.
- **F-10/F-11/F-12/F-19:** 7 pinned SHA-256 совпадают с LF git blob `70d780f`; LF/CRLF дают одинаковый `bundle_digest`, lone CR и tamper отклоняются; два независимых fresh import дают одинаковые `bundle_digest=2f69c714eb3374bb15dcb489f5162878348a8dd8d52b9fb62ef975a58d73d3bf`, `manifest_digest=64649932adf3960ca9fce137d9bdbef3fff1417da90767047a9f7674cc243fb0`, refs (1479), counts, canonical snapshot/quarantine/external-ID digests, при различающихся `recorded_at`; реальный импорт создаёт 1459 claims / 1459 evidence links / 1459 accepted facts; все 1459 проходят `prv.assert_receipt` и проверку полной цепочки; round-trip 1096/0; локальных путей в `backend/db_v2` нет.
- **F-13:** принятый SQL-authority контракт зафиксирован (`models/schema-contract.json`: `sql_migrations`, запрет `create_all`, явные SQL-managed CHECK/index/RLS/trigger/composite-FK исключения); 79 ORM-таблиц/колонок/типов/nullability совпадают с БД, ORM PK/FK/UNIQUE присутствуют, ORM CheckConstraint отсутствует по контракту, `compare_metadata` diff пуст с `include_object`, `create_all(` в коде приложения отсутствует, Alembic clean/repeat/upgrade работает.
- **F-14:** компактный независимый benchmark (PG16.12, 1479/3479/10479 entries): manifest build `3.52/6.02/15.31 s`, validate `4.42/5.02/5.05 s`, activate `2.56/3.19/4.95 s`, read `1.09/1.58/2.09 s`, verify `2.30/2.80/4.04 s`, digest `0.031/0.060/0.180 s`; рост 3479→10479 (×3.01 entries): validate ×1.01, manifest ×2.54 — линейно/предсказуемо. Полная S15/S16 не запускалась; production SLO не заявляется.

## 4. Подтверждённые остаточные и новые дефекты

Полная таблица — `new-findings.csv`. Ни один из них не замаскирован успешными тестами других механизмов.

| ID | Severity | Суть | Доказательство |
| --- | --- | --- | --- |
| **NF-01** | P1 | Bounded coverage criteria произвольны и не проверяются на соответствие составу манифеста: срез с Program One проходит validate как bounded с criteria «ONLY Program Two; excludes Program One». | `test_f03_full_completeness_bounded_and_historical_preservation` |
| **NF-02** | P1 | Full snapshot для партнёра B совместной программы не включает зависимое направление A; full-выпуск B падает `manifest_reference_not_closed:program->direction`. | `test_f04_joint_agreement_manifest_and_f18_joint_scope` |
| **NF-03** | P1 | `pub.set_release_coverage` проверяет только `release.scope_org_id`, а не `release_required_orgs`: A-only editor меняет coverage смешанного A+B черновика без прав на B. | `test_f02_required_orgs_all_routes_and_cross_org_coverage_gap` |
| **NF-04** | **P0** | Legacy-выпуски 0005 несовместимы с `manifest_content` 0006: старый `content_digest` включал `recorded_at`, новый digest его исключает → все legacy entries дают `entry_digest_mismatch`; non-draft legacy-выпуски нельзя переобъявить (`release_immutable`) или перевалидировать (`invalid_release_transition`); draft с entries нельзя исправить; `verify_release` невалиден, работает только чтение как `legacy_undeclared/declared=false`. | `test_reaudit_migration_upgrade.py`, `raw-results/migration-upgrade-pytest.txt` |
| **NF-05** | P1 | Неоднозначный legacy claim с двумя organization scopes при backfill 0006 молча получает один `organization_id` и не попадает в `unresolved_organization_id`; связанное observation остаётся NULL/reported/fail-closed. | `test_reaudit_migration_upgrade.py` |
| **NF-06** | **P0** | Остаточные межорганизационные write-векторы F-05: (a) A-scope external identifier с subject B; (b) A implementation с B education_standard; (c) A joint_agreement с B document_edition — всё успешно без прав на B. | `test_f05_cross_org_writes_blocked_positive_joint_and_residual_gaps` |
| **NF-07** | P1 | `idn.split_identity` принимает существующий active identity ID как target и переиспользует старый ID вместо создания новых ID. | `test_f15_identity_split_recode_read_helpers_and_residual_target_reuse` |
| **NF-08** | P2 | `validate_release` idempotency digest не включает `coverage_criteria`: после failed validation смена criteria и повтор с тем же ключом возвращает закэшированный failed-результат без `idempotency_conflict`. | `test_nf08_validate_idempotency_ignores_coverage_criteria_change` |

## 5. Публикация: full / bounded / legacy_undeclared

- **full:** полный снимок области проверяет обязательные программы/подразделения/профили/реализации/связи/кампусы/назначения/таксономии; дубликат версии сущности отклоняется; устаревшая/superseded версия и temporal-несовместимость отклоняются; положительный full проходит. Исторический full-выпуск остаётся `verify_release.valid=true` и читается после создания новых версий; новый выпуск со старой версией отклоняется как stale, с новой версией проходит.
- **bounded:** требует явные `criteria` и `scope_org_ids`, равный `release_required_orgs`; помечается `coverage.kind=bounded`, `declared=true`. Однако произвольная строка criteria не проверяется по составу (NF-01), поэтому соответствие заявленных критериев содержимому не гарантируется.
- **legacy_undeclared:** pre-0006 выпуски получают `coverage_kind='legacy_undeclared'`, `declared=false`, читаются через `read_release`/`read_active_release`/`read_release_at`, но `verify_release` возвращает `valid=false` (`coverage_unverified` + `entry_digest_mismatch` + `entry_missing_receipt`). Для non-draft выпусков нормативный путь переобъявления/перевалидации отсутствует (NF-04). Создание нового successor-выпуска с `supersedes_release_id` возможно, но legacy-манифест остаётся undeclared; без пересоздания квитанций новый full-выпуск тех же данных не пройдёт provenance-проверку.
- **Совместные соглашения:** положительный манифест с joint_agreement (A) проходит; full-снимок партнёра B не замкнут по direction A (NF-02).

## 6. Provenance реального импорта

`raw-results/provenance-audit.json`:
- 410 source rows → 389 canonical, 412 observations, 21 quarantine (`missing_program_reference`), 390 external IDs, 226 relations, 2 taxonomy versions (16+22 категории), 1479 entries, 1459 claims / 1459 evidence links / 1459 accepted facts; 0 NULL `organization_id` в 8 provenance-таблицах; round-trip 1096/0.
- **Все 1459** квитанций прошли `prv.assert_receipt` и независимую set-based проверку полной цепи (claim subject/predicate/org/observation ok/evidence available/claim value == canonical value/value_digest == digest(canonical value)).
- Выборка из 9 видов компонентов с квитанциями (organization, campus, org_unit, direction, program, profile, implementation, taxonomy_version, taxonomy_category) прослежена полностью: source artifact (sha256 == payload) → source line locator → observation (ok, known) → claim (subject identity, predicate, typed value) → evidence link (supports, available) → editorial decision (accept, effective, org match) → accepted_fact (scope, digest) → canonical version → manifest entry (content digest matches) → release/activation/read. У всех выборок `raw_value` совпадает с исходной строкой pinned-файла; значения и типы (`text`/`number`) соответствуют предикатам; неизвестные значения сохранены явно (53 `study_form` null/not_stated, 106 `language` null/not_stated, 106 `standard_state=unverified`, 152 `first_admission_year` null, 53 `level_code=not_stated`, 77 `target_unknown=true` admin relations, 21 quarantine).
- **Компоненты без отдельных квитанций (897 из 1479 entries; 582 entries с квитанциями):** designation (153), org_relation (226), program_owner (152), program_unit (152), implementation_unit (108), implementation_campus (106). Для этих видов в реестре `prv.predicate` нет применимых predicate с `field_key`; они проходят через observation/decision provenance chain и content digest записи манифеста. В version entries часть непустых полей также не имеет отдельного predicate (например, descriptions, `*_status`, structural refs, taxonomy definition/ordinal — полный перечень в `provenance-audit.json`); они входят в `manifest_content`/content_digest и observation/decision chain, но не в отдельные accepted_fact-квитанции. Это соответствует политике «квитанция для каждого поддерживаемого predicate», но не является полным per-field receipt покрытием всех атрибутов.
- **Источник:** pinned публичный срез МГТУ `70d780f…` (не production и не приватный дамп). Editorial decisions созданы синтетическим импортным процессом (`accept`); joint-сценарии синтетические; они не выдаются за официальное соглашение или официальные внешние решения.

## 7. Миграция 0005 → 0006

`test_reaudit_migration_upgrade.py` и `raw-results/migration-upgrade-pytest.txt`:
- На 0005 выполнен полный импорт МГТУ (1479 components, 389 canonical, 21 quarantine, 412 observations), созданы 5 legacy-выпусков: draft, validated, historical (completed activation), retracted, active; добавлен ambiguous claim с двумя organization scopes.
- После upgrade: counts и canonical hash сохранены; quarantine 21 сохранён; все 8 immutability-триггеров `tgenabled='O'`; report содержит `legacy_release_coverage_undeclared=5`, unresolved observation/fragment; schema fingerprint upgrade == clean 0006.
- Все legacy-выпуски помечены `legacy_undeclared`. Draft может вызвать `set_release_coverage`, но revalidation падает на `entry_digest_mismatch` и `entry_missing_receipt`. Validated/historical/retracted/active: `set_release_coverage` → `release_immutable`, `validate_release` → `invalid_release_transition`; `read_release`/`read_active_release`/`read_release_at` работают с `declared=false`; `verify_release` невалиден. Причина digest-несовместимости: старый `content_digest` считался по `canonical_entry` с `recorded_at`, новый `manifest_content` `recorded_at` удаляет. Это **NF-04**.
- Ambiguous claim с двумя org scopes получил `organization_id` одного из них и не попал в unresolved report (**NF-05**); связанное observation осталось NULL, попало в unresolved report и отклоняется `prv.require_provenance` (`scope_mismatch`) fail-closed.

## 8. Воспроизводимость и digest

- `bundle_digest` = SHA-256 отсортированного manifest `rel:sha256(LF-normalized bytes)` по 7 pinned-файлам; LF/CRLF нормализуются (полные пары), lone CR и любое изменение байт отклоняются; `bundle_digest` не зависит от CRLF/LF и git-метаданных.
- `manifest_digest` = SHA-256 канонического JSON отсортированных entries (`kind`, `ref`, `scope`, `content_digest`, `schema`, `required`, `references`); `content_digest` = SHA-256 `pub.manifest_content`, который включает canonical id/entity/fields/validity/supersedes/references и для joint_agreement — снимок participants на момент версии, но **исключает** `recorded_at`, observation_id/decision_id/provenance-ссылки, release-метаданные/coverage declaration (coverage фиксируется в validation и проверяется при activation/verify; criteria-несогласованность — NF-01/NF-08). Проверено, что `manifest_content` сохраняет все поля canonical entry (кроме `recorded_at`) и references; два независимых импорта с разными `recorded_at` дают одинаковый digest и одинаковый canonical snapshot digest, при этом counts/quarantine/external IDs/refs совпадают. Существенное содержание (предметные значения, периоды, статусы, связи, участники) не потеряно; исключение `recorded_at`/provenance IDs является осознанным контрактом воспроизводимости, но означает, что digest не связывает точные timestamps записи и ID наблюдений/решений.

## 9. ORM, Alembic и миграционная дисциплина

SQL-миграции закреплены как единственный нормативный DDL-источник; механическое дублирование PostgreSQL CHECK/index/RLS/trigger в ORM не требуется и явно описано в `schema-contract.json`. Проверено: 79 таблиц/колонок/типов/nullability совпадают, ORM PK/FK/UNIQUE присутствуют в БД, CheckConstraint в ORM отсутствует по контракту, `create_all` в приложении отсутствует, `compare_metadata` с `include_object` пуст, чистая установка/повтор/upgrade дают одинаковый schema fingerprint. Опасного schema drift не выявлено. Alembic downgrade запрещён (forward-only).

## 10. Конкурентность, история и ограничения

F-08/F-09/F-16 подтверждены независимыми конкурентными тестами (см. §3). **KL-01** (commit-time visibility: `recorded_at` — время записи, не commit; полная реконструкция commit-time не реализована) остаётся принятым ограничением и не объявляется устранённым. **KL-02** (owner/DBA bypass, остаточное сетевое окно после emit_gate, отсутствие внешнего login/SSO/TLS/outbox delivery) и **KL-03** (T45, taxonomy-22 historical migration, 21 quarantine) остаются явными ограничениями; **BLOCKED-01/02** (production parity/PITR/RPO/RTO; слепая проверка нового вуза/реальное соглашение) остаются внешними блокерами и не превращаются в автоматические блокеры локального следующего модуля, но production остаётся NO-GO.

## 11. Матрица приёмки (21 критерий)

`acceptance-matrix.csv`: **10 PASS, 9 PARTIAL, 2 FAIL**.
- **FAIL:** AC-13 (межорганизационная изоляция: NF-06, NF-03) и AC-21 (готовность зависимостей Stage 05.2/05.3: NOT READY из-за NF-01…NF-08).
- **PARTIAL:** AC-06, AC-07, AC-08, AC-09, AC-10, AC-14, AC-15, AC-16, AC-17.
- **PASS:** AC-01, AC-02, AC-03, AC-04, AC-05, AC-11, AC-12, AC-18, AC-19, AC-20.

## 12. Решение

**Stage 05.1 (изолированный контур): NO-GO.** Первоначальные критические нарушения в основном устранены (15/19 F-находок VERIFIED_FIXED; 43/43 product tests; 19/19 независимых тестов-проверок/характеризаций), но подтверждены блокирующие остаточные дефекты: **P0 NF-06** (F-05 межорганизационные write-векторы), **P0 NF-04** (несовместимость legacy-выпусков и отсутствие нормативного пути переобъявления/перевалидации после 0005→0006), а также **P1 NF-01/NF-02/NF-03/NF-05/NF-07** и **P2 NF-08**. F-03, F-05, F-15, F-17 остаются PARTIALLY_FIXED. Условия завершения Stage 05.1.1 не выполнены: «отсутствуют новые блокирующие регрессии» и «миграция и развёртывание воспроизводимы» с сохранением семантики legacy-выпусков не подтверждены.

**Stage 05.2: NO-GO** (отдельное решение; зависимости не готовы; начинать Stage 05.2 запрещено до устранения NF-01…NF-08 и повторной независимой проверки). **Production: NO-GO / BLOCKED-01** до отдельного разрешённого контура parity/PITR/RPO/RTO и внешних условий.

Подробное решение и условия повторного рассмотрения — `GO-NO-GO.md`.
