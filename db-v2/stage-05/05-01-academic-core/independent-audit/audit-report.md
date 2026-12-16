# Stage 05.1 — независимый отчёт о технической приёмке

**Проверенная реализация:** product `db-v2/physical-implementation` @
`8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a`, research `db-v2/stage-05-physical-implementation`
@ `57061821a54746625c260dff1893359045d4bb8e`.
**Итог:** **NO-GO** для Stage 05.1 в текущем виде; **NO-GO** для Stage 05.2/05.3 и production.

## 1. Резюме

Независимая проверка подтвердила заявленные количественные характеристики физического слоя
(79 таблиц, 153 функции, 93 SECURITY DEFINER, 79/79 RLS, отсутствие табличных прав/ PUBLIC EXECUTE,
25 тестов, импорт 410→389/21/390/1096, backup/restore), но выявила **блокирующие P0-дефекты**,
которые распространяются на публикацию, межорганизационную безопасность, целостность квитанций
и конкурентные операции:

- **Все три замечания предварительного внешнего ревью подтверждены** (P0.1 → F-01, P0.2 → F-02,
  P0.3 → F-03), ни одно не опровергнуто.
- Дополнительно подтверждены: межорганизационная запись канонических/идентификационных данных
  (F-05), эскалация через `gov.create_grant`/`revoke_grant` (F-06), дефекты `prv.accepted_fact` и
  редакционного решения (F-07), конкурентные дефекты публикации: инверсия timestamp и обход
  отзыва (F-08), дефект `unmerge` (F-09), несоответствие pinned SHA для taxonomy-файлов (F-10),
  невоспроизводимость manifest digest между чистыми импортами (F-11), обход claims/receipts в
  реальном импорте (F-12), неполный ORM parity (F-13), суперлинейный scaling (F-14),
  неполный scope `read_joint_implementation` (F-18). Зафиксированы статические риски F-15…F-17,
  F-19.
- Два утверждения предыдущего агента опровергнуты: универсальная оценка «валидация 1479 записей
  занимает десятки секунд» (на независимом стенде ≈1.05 s) и «расхождений ORM/фактической БД не
  выявлено» (ORM не содержит 187 CHECK, 126 индексов и большинства UNIQUE).

## 2. M0 — входной контроль и воспроизведение

### 2.1 SHA и границы изменений

- Product HEAD: `8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a` (checkout detached на чистом клоне).
- Research HEAD: `57061821a54746625c260dff1893359045d4bb8e` (база аудита; аудит-ветка
  `db-v2/stage-05-01-independent-audit`).
- `git diff --stat 70d780f3d0c59f3ca2b6b8428136d039af93cfd7..8d1da8f` — **46 файлов, +15471
  строк**, все в `backend/db_v2/`; существующий backend/frontend/DB 1.0 не затронуты.
- PostgreSQL 16.12 (`server_version_num=160012`), Python 3.11.9, SQLAlchemy 2.0.36,
  Alembic 1.14.0, psycopg 3.3.4, pytest 8.3.4.

### 2.2 Миграции, deploy и guard

- Все пять миграций `0001_foundation`…`0005_publication` применяются с нуля на пустой БД; повторный
  `alembic upgrade head` — exit 0, без изменений; `db2_meta.alembic_version_db2` = `0005_publication`.
- `deploy_isolated.py` отклоняет `environment=production`, не-loopback host и имя БД вне
  `andromeda_db2_(test|ci)_<id>` (код возврата ≠0; независимый тест `test_guard_rejects_unsafe_targets`).
- `pg_dump --format=custom` + `pg_restore --clean --if-exists` на новую БД: `read_active_release`
  совпадает до/после, `verify_release.valid=true`, число entries сохранено; независимый тест
  `test_pg_dump_restore_preserves_release_and_reads` PASS.
- Существующий набор тестов в чистом клоне (PG16.12): **25 passed / 0 failed / 0 skipped**,
  135.44 s (`raw-results/m0/existing-25-pytest.txt`). Важно: тест
  `test_m5_import.py::test_tampered_pinned_source_is_rejected` захардкожен на
  `D:\andromeda-product-stage05` (F-19), поэтому на машине без этого каталога fresh-clone прогон
  не воспроизводим, несмотря на PASS в текущем окружении.

### 2.3 Фактическая физическая схема (независимый запрос к БД)

| Показатель | Заявлено | Проверено |
| --- | ---: | ---: |
| Прикладные схемы | 8 (`gov,ing,idn,prv,core,cls,prg,pub`) | 8 ✔ |
| Базовые таблицы | 79 | 79 ✔ (`gov`9,`ing`3,`idn`8,`prv`14,`core`15,`cls`3,`prg`19,`pub`8) |
| Views | 1 (`prv.version_catalog`) | 1 ✔ |
| Функции | 153 | 153 ✔ |
| SECURITY DEFINER | 93 | 93 ✔; все имеют `search_path` с `pg_catalog, pg_temp` (0 нарушений) |
| PUBLIC EXECUTE | 0 | 0 ✔ |
| RLS включён | 79/79 | 79/79 ✔; политик 0 (default-deny) |
| Права прикладных ролей на таблицы/колонки/последовательности | 0 | 0 ✔ |
| Владелец | `andromeda_db2_owner` | 80/80 объектов (79 таблиц + view) ✔ |
| Ограничения | 79 PK / 216 FK / 187 CHECK / 27 UNIQUE / 6 constraint triggers | ✔ |
| Индексы / триггеры | 126 / 124 | ✔ |
| SQLAlchemy таблиц/колонок | 79 | 79/79 таблиц, колонки совпадают; **ограничения/индексы не совпадают — F-13** |

Полный JSON — `raw-results/m0/physical-claims-verification.json`.

## 3. M1 — безопасность и публикация

### 3.1 P0.1 — межорганизационное добавление объекта в выпуск (F-01): CONFIRMED

`pub.add_release_entry()` (`0005_publication.sql:836-879`) проверяет `edit` только на
`release.scope_org_id`, затем без проверки владельца объекта вычисляет `canonical_entry` и
добавляет запись. `_collect_manifest_errors`/`_collect_provenance_errors` (`676-797`) не сверяют
организацию компонента/решения с областью выпуска; `validate_release` требует `decide` только на
`scope_org_id`; `activate_release` использует неполный `release_required_orgs`.

Воспроизведено (`test_finding_audit_p01_cross_org_manifest_leaks_data_and_bypasses_scope_checks`):
A editor (edit/publish только A) добавил в выпуск A компоненты B (organization, org_unit, campus,
direction, education_standard, taxonomy_version/category, designation, org_relation). A reviewer
(decide только A) получил `validation.status=passed`; A editor активировал выпуск; A reader
(read только A) через `read_release`, `read_active_release`, `read_release_at`, `verify_release`
(а также `emit_gate` для org A) получил канонические данные B: официальное название/сайт
организации, имя/код подразделения, кампус, код направления, стандарт B. `release_required_orgs`
вернул только `[A]`.

Второй тест (`test_finding_audit_p01_foreign_program_and_implementation_families_validate_but_activate_requires_owner`)
подтвердил, что `add_release_entry` принимает **все** проверенные семейства B (program, program_owner,
profile, implementation, implementation_unit, implementation_campus, classifier_entry,
designation, org_relation, taxonomy, joint_agreement, program_unit), и полный A+B манифест
проходит validation A-ревьюером. Активация блокируется только для семейств, где
`release_required_orgs` видит владельца программы/участника; это не проверка области, а
частичный побочный эффект.

**Влияние:** межорганизационная утечка через публичный выпуск, неавторизованная публикация чужих
сущностей, подрыв доверия к манифесту. **Исправление:** проверять полномочия на организации-
владельцы каждого компонента при добавлении/валидации/активации/чтении; запрещать компоненты
вне области выпуска/разрешённой совместной области; проверять решение/провенанс на соответствие
области.

### 3.2 P0.2 — неполное определение необходимых полномочий (F-02): CONFIRMED

`pub.release_required_orgs()` (`0005_publication.sql:633-674`) учитывает только:
`release.scope_org_id`, `program_owner` (для program entries), `implementation_participant`
(для implementation entries), `core.joint_agreement.organization_id` и участников
(`joint_agreement` entries). Не учитываются:

- `organization` (`organization_id`), `external_organization`, `org_unit`, `campus`
  (`campus_version.organization_id` и `campus_organization.target_organization_id`),
  `education_standard`, `taxonomy_version`, `taxonomy_category`, `classifier_entry`;
- `direction.organization_id`, `profile_version.organization_id`,
  `implementation_version.organization_id`, provenance-организации `designation`, `org_relation`,
  `program_owner`, `program_unit`, `implementation_unit`, `implementation_campus`,
  `implementation_participant`, `program_relation`;
- организации, появляющиеся только в не-манифестных связях (например
  `campus_organization`, profile/standard владельцы, joint agreement owner/участники).

Воспроизведено на всех маршрутах: `validate_release`, `activate_release`, `read_release`,
`read_active_release`, `read_release_at`, `verify_release`, `emit_gate` (с org A) — все проходят с
правами только A при наличии данных B; `read_joint_implementation` после добавления C в
`joint_agreement` не требует `read` на C (тест
`test_finding_audit_p02_read_joint_implementation_omits_agreement_party_scope`: C —
участник соглашения, `access_allowed(C)=false`, но чтение успешно, `organizations=[A,B]`).
Отдельно отмечено: `p_val_release_org` в `_collect_manifest_errors` не используется, а
`release_required_orgs` не выдана прикладным ролям как публичный контракт для будущих потребителей.

**Исправление:** единый полный расчёт организаций по фактическому содержанию манифеста и
нормативным владельцам/сторонам, используемый всеми маршрутами; fail-closed при неизвестной
организации; release-aware emit_gate; тесты на каждый маршрут.

### 3.3 P0.3 — полнота манифеста и совместимость версий (F-03): CONFIRMED

`_collect_manifest_errors()` (`676-764`) проверяет: политику/канал, непустоту, наличие каждой
canonical entry, digest entry, совпадение ссылок, замкнутость по `kind|entity_id`, наличие хотя бы
одной записи каждого обязательного типа. Он не проверяет полноту области, актуальность версий,
совместимость периодов, глобальные дубликаты сущностей без входящих ссылок и не имеет модели
явного охвата (в `pub.release`/`pub.release_validation`/payload нет coverage/partial).

Воспроизведены все сценарии (`test_finding_audit_p03_manifest_completeness_and_version_consistency_gaps`):
пропуск программы, подразделения, связанного профиля, реализации; удаление связи
`program_owner`; две несовместимые версии одной программы (несущей сущности); старая/перекрытая
версия профиля при наличии superseding v2; старая direction-версия 2020-2021 с действующей
программой 2026; отсутствие маркера частичного охвата — все проходят validation (а часть и
активацию) как полный выпуск.

**Разграничение:** частичный выпуск нормативно допустим только при **явно заявленном охвате**;
ссылочная замкнутость не равна полноте канонического состава; совместимость версий/периодов —
отдельная проверка. В текущей реализации всё это отсутствует.

### 3.4 Дополнительные дефекты публикации

- **F-04 (CONFIRMED, P1):** `entry_references('joint_agreement', ...)` (`595-605`) возвращает
  organization agreement и DISTINCT organization participants; ведущая организация входит в оба
  RETURN QUERY, а `release_manifest_reference` (PK + ON CONFLICT DO NOTHING) схлопывает дубль.
  Сравнение с computed refs (без DISTINCT) даёт `manifest_reference_mismatch:joint_agreement:…` —
  любой манифест с совместным соглашением не проходит validation. Воспроизведено в тесте
  F-01/F-04: выпуск с joint_agreement отклонён с этой ошибкой.
- **F-08 (CONFIRMED, P0):** см. §5.

### 3.5 Реестр SECURITY DEFINER и права доступа

`function-access-registry.csv` содержит все **78 экспортируемых** SECURITY DEFINER функций (из 93;
остальные 15 — внутренние helper/trigger-функции без грантов прикладным ролям). Выборочные и
полные проверки:

- Все 93 SECURITY DEFINER имеют `search_path = pg_catalog, pg_temp`; PUBLIC не имеет EXECUTE;
  прикладные роли не имеют табличных/колоночных/sequence-прав; прямой SQL от всех 5 логин-ролей
  даёт 42501 (подтверждено существующими и независимыми проверками).
- **F-05 (CONFIRMED, P0):** проверка области во многих пишущих функциях ограничена
  `p_organization_id` (провенанс/инициатор), но не владельцем целевого объекта/стороны
  совместного объекта. Воспроизведено (`test_finding_audit_p0_cross_org_editor_writes_foreign_identity_and_joint_objects`):
  A-only editor `add_designation` организации B; `rename_entity` B; `register_external_identifier`
  в scope B; `create_joint_program` с B; `add_program_owner` A к программе B; `add_implementation_participant`
  A к реализации B; `add_implementation_version` к реализации B с organization_id=A;
  `add_joint_agreement_participant` C в соглашение; `merge_identity` B→A (B становится
  `merged_into=A`). Затронуты также `add_campus_version`, `add_campus_organization`,
  `create_org_relation` (циклы scoped по organization_id), `create_joint_agreement`/version,
  `add_profile_version`, `add_program_unit`, `add_implementation_unit/campus`, `create_program_relation`,
  taxonomy version/category, `cls`/`prg` cross-org parents (подробно в registry).
- **F-06 (CONFIRMED, P0):** `gov.create_grant` проверяет `administer` только на
  `p_admin_organization_id`, но не ограничивает создаваемый scope этой организацией и проверяет
  `p_decision_id` лишь по существованию; `revoke_grant` отзывает grant по UUID без проверки
  принадлежности области администратора. Воспроизведено: service A создал grant `edit` на B для
  нового actor, тот создал org_unit в B; service A отозвал read-grant B.
- **F-15/F-16 (STATIC_RISK, P1):** `idn.canonical_identity`/`resolve_identity_at` доступны всем
  ролям без проверки области; `split_identity` не создаёт новые ID и разрешает повторный split из
  другой организации; `resolve_identity_at` игнорирует split redirects; `recode_external_identifier`
  обходит классификацию пересечений периодов (`new_scope` форсируется); `emit_gate` для
  grant с `organization_scope_value=NULL` (unrestricted) берёт shared lock `gov:access:org:<uuid>`,
  тогда как revoke/grant trigger — `gov:access:org:global` (не сериализуются);
  `capture_lease` не проверяет организацию/право. Подробные доказательства и строки — в
  `findings.csv` и registry.
- **F-18 (CONFIRMED, P1):** `prg.read_joint_implementation` не включает joint agreement
  owner/participants и profile/standard владельцев в требуемый scope (см. §3.2).

## 4. M2 — целостность, идентичность, история

### 4.1 Квитанции accepted_fact и редакционное решение (F-07): CONFIRMED

`prv.accept_fact()` (`0004_identity_provenance.sql:1747-1831`) проверяет `edit` на
`p_organization_id`, наличие effective decision в этой организации (без `decision_kind`),
canonical version/target/digest; `assert_receipt()` (`1670-1734`) проверяет subject/predicate
каждого claim, наличие observation или evidence_link, наличие **хотя бы одного** scope при
непустом `canonical_owner_orgs`, digest canonical value и **хотя бы один** claim с совпадающим
значением. `canonical_owner_orgs` (`1375-1413`) возвращает `[]` для
education_standard/taxonomy_version/taxonomy_category, а для campus/implementation неполон;
`accept_fact` не вызывает `prv.require_provenance` и не проверяет `extraction_status` observation.

Воспроизведено (`test_finding_audit_p0_receipt_accepts_contradictory_failed_observation_and_foreign_scope`):
1) receipt с корректным digest принят с набором claims, включающим семантически ложный claim и
claim на failed/quarantined observation (`extraction_status='failed'`);
2) `decision_kind='reject'` принят `accept_fact` и использован для обычного
`core.create_org_unit` (редакционное решение не ограничено по типу);
3) A editor принял факт о канонической версии программы B с `organization_id=A`, scope=B,
decision A — без прав на B (владелец B проверен в assert_receipt, но право вызывающего на B не
проверялось).
Отдельно `prv.record_claim`/`link_evidence`/`require_provenance` не привязаны к организации
наблюдения/claim (F-17), а `claim_guard` не проверяет `predicate.applicable_kinds`.

### 4.2 Импорт и provenance (F-12, F-17)

Реальный импорт МГТУ создаёт 412 observations, но **0 claims, 0 evidence_link, 0 accepted_fact**
— канонические строки создаются напрямую с observation+decision. Это обходит контур
`claim→evidence→accepted_fact` квитанций, описанный в контракте fact-acceptance.
Провенанс-таблицы `prv.source/source_artifact/document` глобальны (без organization_id);
функции записи проверяют существование/FK, но не принадлежность к организации; `require_provenance`
проверяет `extraction_status='ok'` только у observation и organization_id только у decision,
но не `decision_kind`/target и не organization_id observation/claim (F-17, STATIC_RISK).

### 4.3 Идентичность и время

- Положительные независимые проверки (`test_positive_temporal_identity_overlap_unknown_and_reciprocal_merge`):
  scoped external identifier: new/idempotent_duplicate/reuse_after_period/review_required_unknown_period/
  overlap_conflict/editorial_overlap_allowed; temporal half-open/open-with-value/invalid-interval/
  unknown/open-end/supersedes/retro; конкурентный reciprocal merge — ровно один commit, второй
  отклонён, циклов нет; unmerge восстанавливает active.
- **F-09 (CONFIRMED, P1):** `idn.unmerge_identity` берёт `v_now := clock_timestamp()` (`778`) и
  ставит `identity_redirect.valid_to=v_now` (`819-820`), игнорируя `p_effective_at`, хотя в
  `identity_change.effective_at` записывает `p_effective_at`. Воспроизведено:
  `resolve_identity_at(B, p_effective_at+12h)` возвращает A (merge), хотя по событию unmerge он
  уже должен быть B; redirect.valid_to ≈ now, а не p_effective_at.
- **F-15 (STATIC_RISK, P1):** `split_identity` требует существующие активные target IDs, не
  создаёт новые объекты; `already_split` scoped по organization_id (повтор из другой организации
  обходит); `resolve_identity_at` учитывает только `relation_kind='merge'`; `recode_external_identifier`
  принудительно ставит `resolution_kind='new_scope'` без классификации пересечений периода.
- **KL-01:** commit-time visibility (`recorded_at` vs commit) остаётся ранее принятым
  ограничением (не новый дефект); остальные заявленные гарантии historical semantics проверены и в
  основном подтверждены, кроме F-09/F-15.

## 5. M3 — конкурентность

Независимые тесты на реальных соединениях PostgreSQL (`test_p1_concurrency.py`):

- **F-08.1 timestamp before lock (CONFIRMED, P0):** `v_now := clock_timestamp()` в
  `activate_release` вычисляется до advisory lock (`0005_publication.sql:1002` до `1017`).
  Сценарий: tx1 блокируется на idempotency-записи после проверки прав, tx2 активирует R2 и
  коммитится, затем tx1 активирует R1. Фактически: R1.activated_at < R2.activated_at, хотя R1
  сериализован после R2; R2.deactivated_at = R1.activated_at < R2.activated_at (отрицательный
  интервал); `read_release_at(mid)` возвращает R1 вместо R2. Аналогичный паттерн в
  `retract_release` (`1088` до `1113`).
- **F-08.2 revoke during activation (CONFIRMED, P0):** `activate_release` проверяет
  `authorize_joint` до advisory lock и не перепроверяет grant/epoch после lock; `emit_gate` не
  вызывается. Сценарий: удерживаем advisory lock, активация проходит authorize и ждёт, service
  отзывает publish-grant и коммитит (epoch растёт, editor access_allowed=false), отпускаем lock —
  активация успешно коммитится, создаёт active activation/publication_event/outbox.
- **F-08.3 validate idempotency (CONFIRMED, P1):** digest idempotency в `validate_release`
  (`918-919`) включает release/policy/pv/decision, но не manifest_digest/entries. После failed
  валидации неполного draft добавляются все entries; повтор с тем же ключом возвращает
  закэшированный failed, release остаётся draft, новая validation не создаётся.
- **Положительные результаты:** одинаковый idempotency key при конкурентной активации двумя
  соединениями возвращает одинаковый `activation_id`, создаёт одну activation/publication_event/outbox;
  тот же ключ с другим payload → `idempotency_conflict`; rollback транзакции активации не
  оставляет activation/event/idempotency-записи, повтор после rollback успешен. Существующие
  тесты на циклы орготношений и reciprocal merge также проходят.

## 6. Физическая модель, ORM и миграции

- Структура, PK/FK/CHECK/UNIQUE/индексы/триггеры/RLS/гранты в БД соответствуют заявленным
  counts; миграции forward-only, повтор — no-op; guard корректен.
- **F-13 (CONFIRMED, P1):** SQLAlchemy-модели покрывают 79 таблиц и колонки (0 расхождений
  таблиц/колонок/nullable), но **0 CheckConstraint против 187 в БД, 0 индексов против 126,
  6 UniqueConstraint против 27**; 79 таблиц с расхождением (включая индексы), 62 из них — также
  по CHECK/UNIQUE (`raw-results/m3/orm-vs-db-constraints.json`). `Base.metadata.create_all` не воспроизведёт
  схему/инварианты; утверждение previous agent «расхождений ORM/фактической БД не выявлено»
  опровергнуто (REFUTED-02).
- **F-05/F-17** показывают, что часть CHECK/FK (например, organization_id сущности против
  организации версии/связи, provenance-организация) отсутствует или обходится через функции.
- Пригодность для ADM/CUR: схема разделена по схемам/доменам и имеет расширяемые типизированные
  таблицы; однако до исправления F-01…F-08 и F-13 добавлять ADM/CUR нельзя — они унаследуют
  неполную авторизацию/манифест/квитанции и дрейф ORM.

## 7. Реальный импорт МГТУ

Независимый тест `test_real_bmstu_import_roundtrip_control_rows_and_fresh_clone_hash_issue`:

- Исходные 5 JSONL: universities 1, departments 77, directions 53, educational_programs 152,
  program_offerings 127 = **410**; 21 offering без `educational_program_key` → quarantine
  `missing_program_reference`.
- Импорт через прикладные роли: **412 observations** (410 строк + 2 taxonomy), **389 canonical**
  (1 организация, 77 подразделений, 53 направления, 152 программы, 152 профиля, 106 реализаций),
  **390 external identifiers**, 2 таксономии (16+22=38 категорий), 226 орготношений
  (77 legal + 72 site + 77 unknown admin), 108 implementation_unit, 106 campus links,
  unknowns: unit_campus_unknown=5, study_form_not_stated=53, language_not_stated=106,
  standard_unverified=106, campus_unknown=0; `bundle_digest=9e23924e...`.
- Контрольные строки (университет, department #38, direction #20, program #75, offering,
  quarantined offering) прослежены до `prv.observation.raw_value` и `prv.source_artifact.payload`
  (совпадение с исходной строкой файла), связей/канонических полей и quarantine raw_payload.
- Round-trip фактически вернул **checked=1096, errors=0**; повтор импорта `replayed=true` без
  дублей; конфликтующий payload digest → `idempotency_conflict`.
- **F-10 (CONFIRMED, P1):** из 7 pinned SHA только 5 JSONL совпадают с git blob commit
  70d780f; для `taxonomy.py` и `discipline.py` pinned-константы являются SHA-256 CRLF-рабочей
  копии (`db9f…`, `c780…`), тогда как git blob имеет LF-байты (`d159…`, `26e1…`). LF-копия
  (чистый checkout `core.autocrlf=false`/Linux) падает `SourceIntegrityError: source digest mismatch`.
  Это нарушает воспроизводимость pinned source.
- **F-11 (CONFIRMED, P1):** два независимых чистых импорта дают одинаковые counts/bundle_digest,
  но **разные manifest_digest** (в независимом прогоне `7dc41f8980…`, а не опубликованный
  `98f78294…`), так как canonical UUID генерируются случайно и входят в digest/сортировку.
  Опубликованный digest первого выпуска не воспроизводится с чистого клона.
- **F-12 (CONFIRMED, P1):** несмотря на 412 observations, `prv.claim=0`, `prv.accepted_fact=0`,
  `prv.evidence_link=0` — реальный импорт обходит квитанции/claims.
- **F-19 (STATIC_RISK, P1):** `tests/test_m5_import.py:131` копирует файлы из абсолютного
  `D:\andromeda-product-stage05`; на чистом хосте тест tampered source не воспроизводится.

## 8. Производительность (P2)

Измерено на независимом одноразовом кластере PG16.12 (`raw-results/m3/performance.json`,
скрипт `reproduction-tests/benchmark_performance.py`):

| Операция (1479 entries, последний прогон) | Время |
| --- | ---: |
| Импорт МГТУ через прикладные роли | 3.09 s |
| Построение манифеста (create_release + 1479 add_release_entry) | 1.86 s (add entries 1.85 s; mean 1.25 ms/entry, max 20.9 ms) |
| Decision | 0.014 s |
| Validate release | 1.18 s |
| Activate release | 1.08 s |
| Read release | 0.68 s |
| Verify release | 1.09 s |
| compute_manifest_digest | 0.038 s |
| _collect_manifest_errors | 0.865 s |
| _collect_provenance_errors | 0.298 s |
| Размер БД | 12.87 MB → 19.94 MB (delta 7.07 MB) |
| WAL за импорт+выпуск | 29 774 168 bytes в последнем прогоне (7 064 624 bytes в первом; зависит от checkpoint/full-page writes) |

`EXPLAIN ANALYZE` (формат JSON): compute_manifest_digest 32.9 ms, collect_manifest_errors 765 ms,
collect_provenance_errors 261 ms, version_catalog lookup 0.17 ms.

Scaling (добавление валидных несвязанных `external_organization` entries, closure/проверки
остаются passed): 1679 → 1.40 s, 1879 → 1.59 s, 2279 → 1.98 s, 3079 → 3.04 s. Рост +83%
entry count даёт +216% времени; сверхлинейный рост. Статический источник риска:
`jsonb_set`-копирование растущей карты `v_manifest_map` на каждой записи
(`0005_publication.sql:723-725`), два полных прохода с повторным `canonical_entry`/
`entry_references` (`713-756`), коррелированный `jsonb_agg` в digest (`620-628`), per-entry
provenance запросы (`775-795`). На данном объёме абсолютные времена хорошие (заявление о
«десятках секунд» — REFUTED-01), но на десятках тысяч entries и мультивузе требуется
set-based оптимизация (F-14, P2).

## 9. Опровергнутые замечания и известные ограничения

- **REFUTED-01:** «валидация/активация 1479 записей ~десятки секунд» не воспроизведена на
  независимом стенде (≈1.05–1.18 s validate / 0.96–1.08 s activate); оценка зависит от стенда,
  не является универсальным свойством.
- **REFUTED-02:** «расхождений ORM/фактической БД не выявлено» опровергнуто (F-13).
- **KL-01:** commit-time visibility (`recorded_at` ≠ commit) — ранее принятое ограничение,
  не новый дефект.
- **KL-02:** owner/DBA bypass, сетевое окно после `emit_gate`, отсутствие IdP/SSO/TLS/HTTP/
  outbox delivery — известные ограничения инфраструктурного контура.
- **KL-03 / BLOCKED-02:** T45/реальное совместное соглашение синтетическое, taxonomy-22
  historical migration (14 915/4 240 needs_review) не выполнялась, 21 quarantined offering
  остаётся в карантине.
- **BLOCKED-01:** production parity/PITR/RPO/RTO не проверялись (production не опрашивался);
  локальный pg_dump/pg_restore PASS.

## 10. Матрица приёмки

Все 21 условие — в `acceptance-matrix.csv`. Сводка: PASS — 5 (AC-01…AC-04, AC-19);
FAIL — 9 (AC-05, AC-08, AC-09, AC-12, AC-13, AC-14, AC-15, AC-17, AC-21);
PARTIAL — 7 (AC-06, AC-07, AC-10, AC-11, AC-16, AC-18, AC-20). Критический
дефект не компенсируется числом успешных тестов: 25/25 существующих и 17/17 независимых тестов
проходят, но они в основном проверяют положительные/внутренние сценарии и не покрывают
межорганизационные/полнотные/квитанционные/конкурентные нарушения, воспроизведённые аудитом.

## 11. Вывод

Физическая реализация является содержательным прототипом с хорошей базовой дисциплиной
(изоляция схем, RLS default-deny, append-only версии, детерминированные проверки digest и
частичная конкурентная сериализация), но **не может быть принята как Stage 05.1** и не может
служить основанием для Stage 05.2/05.3: подтверждённые P0-дефекты нарушают
межорганизационную безопасность, полноту и область публикации, целостность квитанций и
конкурентную корректность. Требуется исправление блокирующих findings и повторный независимый
аудит (см. `remediation-plan.md`, `GO-NO-GO.md`).
