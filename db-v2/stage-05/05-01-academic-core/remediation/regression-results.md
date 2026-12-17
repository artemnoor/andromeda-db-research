# Результаты тестирования и регрессий

## 1. Baseline до изменений

| Набор | Код | Результат | Файл |
| --- | --- | --- | --- |
| 25 исходных product тестов | `8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a` | **25 passed / 0 failed / 0 skipped** (126.91 s) | `raw-results/baseline-product25.txt` |
| 17 независимых audit тестов | audit `8b179039ef55f6ce20a91ba5f6bb8393d03c1093` | **17 passed / 0 failed / 0 skipped** (86.25 s) — дефекты воспроизведены | `raw-results/baseline-audit17.txt` |

Окружение baseline: одноразовый локальный PostgreSQL 16.12 (`server_version_num=160012`),
Python 3.11.9; production не использовался.

## 2. Итоговый product suite (свежий клон)

- Коммит: `91ea1b6bb0a4df5ab4060fc0755f631302c85037` (ветка `db-v2/physical-implementation`),
  single-branch fresh clone, рабочее дерево чистое.
- Команда: `python -m pytest backend/db_v2/tests -q` (PYTHONPATH=`<product-clone>/backend/db_v2`).
- Результат: **43 passed / 0 failed / 0 skipped** за 377.85 s; 3 non-failing warnings
  (SQLAlchemy SAWarning про `dialect_options` в Alembic `compare_metadata` и два
  Alembic-уведомления о computed defaults `prv.source_artifact.sha256/byte_size`).
- Состав: 25 исходных тестов (обновлены только для нормативных изменений: mandatory receipts,
  права на все затронутые организации, checked read API, новые split ID, контроль scope) +
  18 новых remediation-тестов. Исходные проверки не удалялись и не ослаблялись.

| Файл remediation-тестов | Тестов | Покрытие |
| --- | --- | --- |
| `test_remediation_publication.py` | 4 | F-01, F-02, F-03, F-04, F-18 |
| `test_remediation_security.py` | 4 | F-05, F-06, F-07, F-15, F-16, F-17 |
| `test_remediation_concurrency.py` | 5 | F-08 (4 сценария, включая retract race), F-09 |
| `test_remediation_import_repro.py` | 2 | F-10, F-11, F-12, F-19 |
| `test_remediation_orm_contract.py` | 1 | F-13, REFUTED-02 |
| `test_remediation_performance.py` | 1 | F-14 (10479 entries) |
| `test_remediation_migration_upgrade.py` | 1 | F-17/F-13 upgrade 0005→0006 с данными |

Детали ключевых новых проверок:

- **F-01**: все семейства foreign-компонентов (15 видов, включая organization, campus, unit,
  direction, program, owner, profile, implementation, units/campus, designation, org_relation,
  taxonomy) отклоняются при добавлении в release A; позитивный full-выпуск A проходит.
- **F-02**: `release_required_orgs` содержит A и B для манифеста с компонентами B;
  validate/read_release/verify/read_active_release/read_release_at/emit_gate/activate/retract
  без права на B отклоняются `permission_denied`.
- **F-03**: пропуск программы/подразделения/профиля/реализации/связи владельца, дубликат
  версии сущности, устаревшая версия профиля, temporal-несовместимость и отсутствие coverage
  отклоняются; явный bounded slice с criteria/scope_org_ids принимается; позитивный full PASS.
- **F-04**: joint_agreement манифест проходит validate/activate; references дедуплицированы;
  positive joint implementation read scope проверен в F-18.
- **F-05/F-18**: 11 межорганизационных write-векторов отклоняются (designation, rename,
  external identifier, joint program, co-owner, participant, implementation version, merge,
  campus sharing, program relation); авторизованный joint-сценарий с правами A/B/C проходит;
  reader без права на C отклоняется на `read_joint_implementation`.
- **F-06**: foreign organization scope, unrestricted scope/global role без глобального
  administer, foreign revoke отклоняются; легальный grant/revoke в своей организации проходит.
- **F-07**: противоречивые claims, reject decision, failed observation, predicate scope mismatch,
  foreign target отклоняются; позитивный receipt и checked read API проходят; чужой reader
  получает `permission_denied`.
- **F-08**: timestamp-инверсия устранена, in-flight activation/retract блокируются отзывом
  grant, validate idempotency при изменённом манифесте возвращает `idempotency_conflict`,
  конкурентная активация с одинаковым ключом идемпотентна; rollback/retry не оставляют следов.
- **F-09**: `identity_redirect.valid_to = effective_at`; resolve до/после unmerge возвращает
  A/B соответственно.
- **F-10/F-19**: pinned SHA совпадают с LF git blob commit `70d780f`; LF и CRLF копии дают
  одинаковый digest; lone CR/повреждение отклоняются; в тестах/helpers нет локальных путей.
- **F-11/F-12**: два независимых fresh import создают 1459 claims / 1459 evidence links /
  1459 accepted facts, все с organization_id; цепочка receipt→claim→evidence→observation
  полная; bundle_digest, canonical refs и `manifest_digest` совпадают.
- **F-13/REFUTED-02**: модели/колонки/типы/PK/FK/selected UNIQUE совпадают с БД, Alembic
  autogenerate diff пуст с `include_object`, `create_all` отсутствует в коде, контракт
  SQL-authority зафиксирован.
- **F-14/REFUTED-01**: 10479-entry полный выпуск проходит validate; замеры на финальном
  fresh-clone прогоне (секунды, локальный PostgreSQL 16.12): `validate_1479=3.32`,
  `validate_3479=5.05`, `validate_10479=13.08`; `manifest_build_1479=2.95`,
  `manifest_build_10479=22.40`; `digest_10479=0.142`; `activate_1479=1.89`,
  `read_1479=1.00`, `verify_1479=1.58`. Подробно — `raw-results/benchmark-f14.json`.
  Рост 3479→10479 (×3.01 entries) даёт ×2.59 времени validate (линейно/предсказуемо).
- **F-15/F-16/F-17**: split создаёт новые ID и target resolver; ambiguous split fail-closed;
  recode overlap отклоняется; старые unchecked read helpers недоступны app-ролям (42501),
  checked API работают; emit_gate сериализуется с revoke (global+org lock), capture_lease
  проверяет организацию и права; cross-org provenance reuse/failed observation отклоняются;
  после fresh import нет NULL organization_id.

## 3. Исторический независимый audit suite на remediation

Набор `8b179039…` (17 тестов, без изменений) против product `91ea1b6…`:
**1 passed / 16 failed in 90.78 s**. Это ожидаемый исторический результат: тесты были
написаны для фиксации дефектов до remediation. Полная таблица причин —
`raw-results/audit17-on-remediation.md`. Кратко:

- 11 тестов падают на assert старого дефектного поведения (утечка/обход теперь отклоняются
  `permission_denied`/`invalid_*`, старые проверки ожидали успех);
- 2 теста падают из-за старого assertion, что digest различается (`r1.digest != r2.digest`),
  тогда как теперь digest совпадает;
- 1 тест жёстко проверяет старые CRLF-хэши pinned-файлов;
- 3 старых positive/race теста публикуют synthetic/BMSTU release без обязательных
  accepted-fact receipts либо строят merge без прав второй организации, поэтому теперь
  корректно отклоняются; соответствующие позитивные сценарии покрыты обновлёнными тестами
  product (43 passed).

Эти падения не являются регрессией: ни один из них не демонстрирует успешный обход нового
контракта; независимая re-audition должна использовать обновлённые тесты/ожидания.

## 4. Специальные проверки

| Проверка | Результат | Доказательство |
| --- | --- | --- |
| Upgrade 0005→0006 на заполненной БД | PASS; report `backfill_organization_id` 1/1/1/1/1/1 для observation/fragment/artifact/edition/document/source; claim/evidence 0 (в seed не было); unresolved 0; все 8 immutability triggers включены (`O`); legacy release `legacy_undeclared` | `test_remediation_migration_upgrade.py`; `raw-results/import-migration-evidence.json` |
| Schema deploy/reproducibility | PASS в полном suite (2 одинаковых schema fingerprint, повтор Alembic no-op, 79 таблиц владельца `andromeda_db2_owner`, 0 SELECT-грантов у reader) | `test_m6_deployment.py` в `raw-results/final-product43.txt` |
| Backup/restore | PASS: `pg_dump`/`pg_restore` первого выпуска, проверка active release/verify/дальнейшая активация | `test_m6_recovery.py` |
| Import round-trip | 1096 проверок / 0 ошибок; counts/quarantine/taxonomies 16/22 | `raw-results/import-migration-evidence.json` |
| Product toolchain | Python 3.11.9; SQLAlchemy 2.0.36; Alembic 1.14.0; psycopg 3.3.4; pytest 8.3.4; PostgreSQL 16.12 | `evidence/fresh-clone-verification.json` |
