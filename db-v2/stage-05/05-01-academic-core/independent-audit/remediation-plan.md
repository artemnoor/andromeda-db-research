# Stage 05.1 — план минимальных исправлений (для DeepSeek)

> Не начинать Stage 05.2/05.3 до закрытия P0 и повторного независимого аудита.
> Исправления должны быть минимальными и сопровождаться постоянными регрессионными тестами.
> Каждый пункт содержит критерий приёмки; подробные доказательства — в `findings.csv`.

## Блокирующие P0 (обязательно до повторной приёмки)

### 1. F-01 — проверка прав на целевой компонент публикации
- **Где:** `0005_publication.sql` `pub.add_release_entry`, `pub.validate_release`,
  `pub._collect_manifest_errors`, `pub._collect_provenance_errors`.
- **Что сделать:** при добавлении/валидации/активации вычислять организации-владельцы
  канонического компонента (см. F-02) и требовать `edit` (для add) / `decide` или соответствующее
  право на каждую область; сверять `organization_id` записи/решения с допустимой областью
  выпуска (scope org + явно разрешённые shared/joint стороны); запретить компоненты вне области.
- **Критерий:** foreign-компонент A→B отклоняется на `add_release_entry`/`validate_release`;
  положительный выпуск работает; тест F-01 переписан на ожидание отказа.
- **Тест после фикса:** `test_finding_audit_p01_*` (ожидается отказ/scope error).

### 2. F-02 — полный расчёт `release_required_orgs` и единый scope для всех маршрутов
- **Где:** `0005_publication.sql:633-674` + все вызовы (`validate`, `activate`, `retract`,
  `read_release`, `read_active_release`, `read_release_at`, `verify_release`, `read_joint_implementation`).
- **Что сделать:** реализовать один детерминированный расчёт организаций по всем записям
  манифеста: владелец версии (`organization_id` / `organization_version.entity_id`),
  `campus_organization`, program owners, implementation participants/версии,
  joint agreement owner + participants, profile/standard/classifier/taxonomy/designation/
  org_relation/program_relation provenance/endpoint organizations; fail-closed при неизвестной
  организации; использовать во всех маршрутах; `validate_release` должен проверять права/область
  так же, как activation/read; `read_joint_implementation` добавить стороны соглашения и
  владельцев profile/standard.
- **Критерий:** для манифеста с данными B `release_required_orgs` содержит B; любой маршрут
  без права на B отклоняется; `read_joint_implementation` требует C; положительные кейсы PASS.
- **Тест:** F-01/F-02/F-18 (ожидается отказ без прав на все организации).

### 3. F-03 — полнота, охват и совместимость версий манифеста
- **Где:** `0005_publication.sql` (`pub.release`, `pub.release_validation`, `_collect_manifest_errors`,
  `_release_payload`), политика `academic-core-05.1`.
- **Что сделать:** ввести явное поле/контракт coverage (`full`/`partial` с критериями отбора) в
  release/validation/payload; для `full` требовать полный канонический состав области
  (программы, подразделения, связанные профили/реализации/владельцы/связи, campus,
  taxonomy/classifier по политике); глобально отклонять >1 версию одной сущности в манифесте
  (а не только при входящей ссылке); проверять актуальность/supersedes зависимых версий и
  совместимость valid_period/кампании; различать частичный срез с явным охватом от полного.
- **Критерий:** все 9 сценариев F-03 (пропуск программы/подразделения/профиля/реализации/
  связи, две версии, старая версия, несовместимый entity_id-реф, смешение областей) отклоняются
  для полного выпуска; partial допускается только с явным coverage; положительный полный PASS.

### 4. F-05 — межорганизационная запись канонических/идентичностных/совместных данных
- **Где:** `0002_org_core.sql`, `0003_academic.sql`, `0004_identity_provenance.sql`:
  `add_designation`, `add_campus_*`, `create/add_joint_agreement*`, `add_program_owner`,
  `add_profile_version`, `add_implementation_version`, `add_program_unit`,
  `add_implementation_unit/campus/participant`, `create_program_relation`,
  `create_joint_program`, `create_taxonomy_version/category`, `merge_identity`,
  `split_identity`, `unmerge_identity`, `rename_entity`, `register_external_identifier`,
  `recode_external_identifier`, `link_evidence`, `record_claim`, `create_org_relation`.
- **Что сделать:** проверять право на организации-владельцы целевой сущности/всех сторон
  (единый helper `canonical_owner_orgs`/`authorize_joint`); запретить `organization_id` чужой
  сущности через composite FK/триггер; для merge/split/unmerge/rename/recode/joint
  agreement/owner/participant требовать решения/согласия всех затронутых организаций; циклы
  орг/программных отношений считать по всем затронутым организациям или запретить foreign
  endpoints; для внешних идентификаторов проверять право на `organization_scope_id`/subject.
- **Критерий:** A-only операции над B отклоняются `permission_denied`/`scope_mismatch`;
  операции с правами обеих сторон проходят; тест F-05 переписан на ожидание отказов.

### 5. F-06 — границы полномочий `create_grant`/`revoke_grant`
- **Что сделать:** `create_grant` должен ограничивать выдаваемый scope административной
  областью (кроме явного глобального administer), проверять `decision.organization_id`,
  `status='effective'` и допустимый `decision_kind`; `revoke_grant` должен проверять, что
  отзываемый grant входит в область администратора/его решения; запретить role_code grants на
  чужие организации без глобального права.
- **Критерий:** A-администратор не может выдать/отозвать grant на B; тест F-06 подтверждает отказ.

### 6. F-07 — целостность `accepted_fact` и редакционного решения
- **Что сделать:** в `accept_fact`/`accepted_fact_guard`/`assert_receipt` и
  `prv.require_provenance` проверять:
  - `decision_kind` разрешённые для принятия/записи (`accept/publish/correct/...`, не `reject`),
    `decision.organization_id`, `target_refs`/область;
  - права вызывающего на все canonical owner orgs; fail-closed, если owner orgs не определены
    (не пропускать проверку при пустом массиве);
  - все claims receipts: либо ровно выбранные/согласованные claims с совпадающим canonical
    значением, либо явное разрешение конфликта с решением; запретить прикрепление ложных claims;
  - observation.extraction_status='ok', принадлежность observation/claim области и
    `claim_scope`; `claim_guard` должен проверять `predicate.applicable_kinds`;
  - применить те же проверки decision_kind/target в `require_provenance` для всех canonical writers.
- **Критерий:** 4 сценария F-07 отклоняются; положительный receipt с ok observation и валидным
  решением проходит; тесты F-07 подтверждают.

### 7. F-08 — конкурентность/идемпотентность/отзыв публикации
- **Что сделать:**
  - вычислять `v_now`/`activated_at`/`deactivated_at` **после** получения advisory lock в
    `activate_release` и `retract_release` (или использовать время после lock);
  - после получения lock повторно проверять актуальные права/epoch (или вызывать свежий
    emit_gate под shared/exclusive lock) до изменения состояния и до outbox;
  - включить `manifest_digest` (и policy/decision/entries count) в digest идемпотентности
    `validate_release`; при изменении manifest тот же ключ должен давать `idempotency_conflict`
    или новый расчёт, а не старый результат;
  - добавить конкурентные тесты на timestamp-инверсию, revoke-in-flight, validate после
    изменения manifest, retract-гонку.
- **Критерий:** монотонные неотрицательные интервалы активаций; read_release_at корректен;
  отозванный редактор не завершает активацию; stale validation не переиспользуется.

### 8. F-04 — исправить `entry_references` для joint_agreement
- **Что сделать:** дедуплицировать возвращаемые ссылки (`UNION`/`DISTINCT` по `(kind, ref)`),
  либо сравнивать stored/computed как множества; добавить положительный тест манифеста с
  `joint_agreement` (validate+activate+read).
- **Критерий:** joint_agreement манифест проходит validation/activation.

## Важные P1 (до повторной приёмки Stage 05.1; можно параллельно с P0)

### 9. F-09 — unmerge effective_at
- Использовать `p_effective_at` для `identity_redirect.valid_to` (и согласовать
  `recorded_at/valid_from/active`), добавить тест `resolve_identity_at` после unmerge.

### 10. F-10 / F-19 — pinned source и переносимость теста
- Зафиксировать `*.py text eol=lf` (или канонизировать байты) и пересчитать `PINNED_FILES` по
  git blob commit `70d780f`; обновить `import-report`/`REPRODUCE`; заменить в
  `tests/test_m5_import.py:131` абсолютный путь `D:\andromeda-product-stage05` на путь
  текущего checkout; добавить прогон/тест на LF-клоне.

### 11. F-11 — воспроизводимость manifest digest
- Детерминированные UUID (UUIDv5 от source key/kind/org) в импортёре и/или digest по
  стабильным source keys + canonical content; обновить release-verification/import-report;
  тест на два чистых импорта с равным digest.

### 12. F-12 / F-17 — provenance/claims/receipts для реального импорта и область provenance
- Провести импорт через `record_claim`/`evidence_link`/`accept_fact` (или явно обосновать и
  задокументировать исключение с сохранением гарантий); добавить organization/scope в
  provenance-цепочку (source/artifact/document/observation/claim/evidence), проверять
  `applicable_kinds`/observation status/decision kind в `require_provenance`; закрыть F-12/F-17
  тестами.

### 13. F-13 — ORM parity
- Добавить в models все CheckConstraint/UniqueConstraint/Index/composite FK (или официально
  закрепить SQL как единственный DDL-источник + CI parity-тест `metadata↔pg_constraint/pg_indexes`,
  запрещающий `create_all` как deployment); обновить `remaining-limitations.md:90-91`.

### 14. F-18 — scope `read_joint_implementation`
- Расширить расчёт организаций на joint agreement owner/participants и владельцев
  profile/standard; требовать read на каждую; обновить payload/тесты.

### 15. F-15 / F-16 — статические риски идентичности и emit gate
- Привести split к созданию новых ID/повторам по identity group; resolve split redirects или
  явно задокументировать; recode — общая классификация периодов; ограничить read-хелперы
  permission/scope; выдать минимальные grants для temporal/receipt read API после проверки
  доступа; выровнять lock key revoke/emit для unrestricted/global grants и проверять org в
  `capture_lease`.

## P2 (после блокирующих; не полировать сверх необходимости)

### 16. F-14 — производительность
- Заменить `jsonb_set`-карту на temp table/CTE; один set-based проход canonical/digest/refs/
  owner orgs; кэшировать digest/entry digests; бенчмарк ≥10k entries; сохранить/обновить
  `raw-results/m3/performance.json`.

## Порядок и критерии повторного допуска

1. Исправить F-01→F-02→F-03→F-05→F-06→F-07→F-08 (+F-04) и добавить/обновить тесты
   (включая положительные регрессии).
2. Прогнать 25 существующих тестов (после F-19 — на чистом пути без D:\) и независимый
   17-тестовый набор; обновить/добавить тесты, которые сейчас фиксируют дефектное поведение,
   так чтобы после фикса они проверяли отказ/корректный результат.
3. Повторный независимый аудит проверяет: foreign-компоненты отклоняются; required orgs полон;
   неполный манифест отклоняется; ORM parity; fresh LF clone импорт; два fresh import дают
   одинаковый digest; claims/receipts созданы; конкурентные тесты публикации не дают инверсий/
   обхода revoke/stale validation; static риски F-15/F-16 закрыты или явно приняты отдельным
   решением с обоснованием.
4. Только после этого возможно CONDITIONAL/GO для Stage 05.1 (изолированный контур) и
   отдельное решение по Stage 05.2/05.3; production остаётся NO-GO до отдельного parity/PITR/RPO/RTO
   и внешних условий (T45/S15-S19/S17).
