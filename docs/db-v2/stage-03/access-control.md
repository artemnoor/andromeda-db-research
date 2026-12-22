# Права доступа и изоляция университетов

> Компоненты: `gov.actor`, `gov.role`, `gov.permission`, `gov.permission_grant`, `gov.retention_policy`, `gov.editorial_proposal/decision`, `pub.release`, `search.search_document`, `search.embedding`, `car.saved_result`; контракт `contracts/access-revocation.json`; инварианты `INV-GOV-001/002`, `INV-CAR-002`, `INV-PUB-001`, `INV-PRV-005`; гипотезы H10.1/H10.2 (IMPLEMENT), H12.1 DEFER; ADR-023, ADR-024; PG prototype T08.

## 1. Субъекты, роли и различения прав

**Субъекты (`gov.actor`):** анонимный посетитель, зарегистрированный пользователь (опционально), представитель организации, редактор, проверяющий (reviewer), администратор/публикатор, сервисная роль, системный обработчик; внешний IdP/сервис — только opaque `external_subject_ref` без паролей/секретов. Аккаунты не обязательны для посетителя (Stage 02 REQ-GOV-04).

**Различаемые права (`gov.permission.operation`):** чтение (`read`), изменение (`edit`/`propose`), проверка (`review`), публикация (`publish`), просмотр доказательств (`view_evidence`), доступ к черновикам (`view_draft`), просмотр пользовательских данных (`view_user_data`), технические операции (`admin`/`system`/`ingest`). Права не сворачиваются в «администратор всё может»: каждая операция — отдельное permission.

**Область полномочий (`gov.permission_grant`):** `actor_ref` ИЛИ `role_ref` + `permission_ref` + область (organization, module, object, operation, release, data_status) + `valid_period` + `authorization_version` + `status active/revoked/expired` + `granted_by`/`decision_ref`; отзыв меняет статус/`revoked_at` и увеличивает `authorization_version`; запись не удаляется.

## 2. Матрица ролей и прав (логическая)

| Роль | Чтение публичных | Чтение org/private | Предложение | Проверка | Решение | Публикация | Доказательства | Черновики | Пользовательские данные | Технические операции |
|---|---|---|---|---|---|---|---|---|---|---|
| `anonymous_visitor` | да (public, active release) | нет | нет | нет | нет | нет | только public metadata | нет | нет | нет |
| `registered_user` (опц.) | да | только свои/разрешённые | нет (кроме отзыва/удаления своего saved result при policy) | нет | нет | нет | нет | нет | только свои явно | нет |
| `org_representative` | да | своя организация + допустимые общие | по своей области (если grant) | нет | нет | нет | по grant | по grant | нет | нет |
| `editor` | да | организации/модули по grant | да (scope) | да/нет по grant | нет | нет | view_evidence по grant | да | нет | нет |
| `reviewer` | да | по grant | нет/комментарий | да | нет | нет | view_evidence | да | нет | нет |
| `publisher/admin` | да | по grant | да/нет | да/нет | да (решение) | да (release/channel) | да (в пределах области) | да | нет | ограниченно (не DBA) |
| `service_role` | по контракту | по контракту | только разрешённые сервисные команды | нет | нет | нет | нет | нет | saved token path | да (узкие функции) |
| `system_worker` | internal | internal | ingestion/rebuild команды | нет | нет | нет | нет | нет | минимально | да (jobs, без обхода RLS) |
| `dba/owner` | всё (вне модели) | всё | вне модели | вне модели | вне модели | вне модели | всё | всё | всё | всё — threat model |

## 3. PostgreSQL RLS, защищённые представления и роли

- **Логический слой:** RBAC + row-level security policies по области организации/выпуска/статуса/модуля + защищённые compatibility views (`security_invoker`/контролируемые definer-функции) + сервисные роли с минимальными привилегиями. Приложение не имеет прямого DML на канонические таблицы: запись — через контролируемые функции/сервисные роли и контракты.
- **RLS-политика:** `USING (organization_scope satisfied AND release pinned/allowed AND status allowed AND grant active for operation)`; для публичных чтений — только active release/publication + public classification; для редакционных/internal — org scope + grant; для provenance/доказательств — `view_evidence`; для saved results — только opaque-token service path + policy.
- **PG prototype T08:** RLS включён и `FORCE ROW LEVEL SECURITY`; роль `proto_reader` видит только разрешённую организацию/не отозванные строки (count=1 из 3), после отзыва grant — 0; прямой INSERT запрещён; владелец/суперпользователь видит все 3 строки — подтверждает, что **owner bypass** является отдельным threat model, а не закрыт RLS.
- **Представления/проекции:** все read models/Directus/academic_read/поисковые документы/кеши/экспорты обязаны применять ту же политику/версию полномочий; не допускается `SECURITY DEFINER` без фиксированного `search_path`, проверки актора/области и без утечки protected existence.

## 4. Возможные обходы и меры

| Обход | Риск | Мера |
|---|---|---|
| Владелец таблицы/миграционная роль/DBA | может изменить/прочитать всё в обход RLS | отдельная ops-роль, аудит, запрет production доступа без разрешения; threat model; Stage 05 физические привилегии/триггеры; не считать RLS защитой от owner |
| `SECURITY DEFINER` функции | обход RLS/утечка при ошибке search_path/прав | `SET search_path = pg_catalog, ...`; проверка `current_user`/аргумента; минимальные EXECUTE; тесты negative (prototype has_access) |
| Административные роли | широкий доступ | разделение admin/publisher/editor/reviewer; scope grant; аудит; запрет прямого SQL в UI |
| Прямой SQL/клиент | обход API-фильтров | права БД + RLS + views; API не единственная защита; роль API без DML канонических таблиц |
| Производные представления/кеш | устаревшие данные после отзыва/изменения | `authorization_version` в проекции/ответе; проверка при чтении; инвалидация/пересборка; stale/revoked не выдаётся |
| Поисковый индекс/векторы | выдача закрытых/устаревших документов | access filter до ранжирования; версия прав/источника; исключение revoked/stale; пересборка |
| Экспорт/аналитика/фоновые обработчики | агрегаты/выгрузки раскрывают защищённые данные | отдельные права/агрегация с минимальным порогом; запрет экспорта protected полей; audit; retention |
| Кеш браузера/локальный storage | пользовательские данные/избранное | не канонические; очистка/срок; не использовать для защиты серверных данных |

## 5. Протокол отзыва прав

1. Уполномоченный актор инициирует `revoke` (decision/причина); транзакция: `permission_grant.status=revoked`, `revoked_at`, `authorization_version++`, audit event.
2. После commit каждый запрос проверяет активный grant/версию полномочий **до выдачи данных**: API, compatibility views, RLS, поиск, проекции, кеш, экспорт.
3. Производные/поисковые документы/кеши инвалидируются/помечаются stale/revoked; проверка доступа/версии выполняется до ранжирования/выдачи; фоновый rebuild не может повторно открыть доступ (текущая политика).
4. Saved result token resolve проверяет статус/политику/токен; после revoke/expire/delete — недоступен.
5. Аудит отзыва/отказов; метрики ошибок доступа; периодический аудит grant/RLS.
6. **Обязательный негативный сценарий Stage 04:** 100 запросов после отзыва через API/view/поиск/проекцию/кеш/экспорт — 0 успешных защищённых ответов; также SECURITY DEFINER/owner bypass тест с явной фиксацией ограничения.

## 6. Несколько университетов и совместные объекты

- Область организации в grant/RLS; глобальные справочники/стандарты/таксономии читаются публично/по роли; совместная программа/соглашение доступны участникам согласно ролям/политике, не искусственно одному «владельцу»; межвузовские производные — только из разрешённых данных.
- P-14/P-28: RBAC/SSO для записи и rate limiting/quota публичного POST сохранения результата остаются продуктовыми требованиями Stage 05/06 (архитектурные области/контракты подготовлены; реализация не выполнена).

## 7. Проверки и ограничения

- Stage 02: `test_governance.py` (permission matrix conceptual, anonymous/protected separation); 334 passed.
- Stage 03: contract `access-revocation`; guard `access_allowed`/`filter_visible_rows`/revocation; PG prototype T08; mutation M13 killed; validator `MISSING_ACCESS_POLICY`; negative `test_missing_access_policy`; compatibility CMP-20.
- Ограничения: Stage 11 предупреждает — тесты одного кластера не доказывают распределённую безопасность; production/RLS/роли/SSO не проверялись; владелец/DBA обходит RLS; Directus/Playwright runtime BLOCKED; P-28 rate limit/P-14 SSO/P-26 retention legal — открыты.


## 8. Stage 03.1 — fail-closed scope/period/server identity и epoch emit-gate (Defect E/F)

Нормативно поверх §2–5: grant активен только при `status=active`, точном permission, явном scope по всем измерениям (`organization/module/object/operation/release/data_status`) и `valid_period`, содержащем авторитетное серверное время. Каждое измерение различает `explicit`, `explicitly_unrestricted`, `not_applicable`, `unknown`, `omitted`; unknown/omitted всегда deny (fail-closed); unrestricted покрывает только explicit запрос; not_applicable — только явный not_applicable. valid_period обязателен, half-open; future/expired/unknown deny. Идентичность актора только server_session (actor_ref/roles/authorization_version); client-claimed identity игнорируется/отклоняется. `filter_visible_rows` исключает revoked/denied status/unknown/omitted/missing context. Отзыв: `revoke_grant` берёт exclusive `pg_advisory_xact_lock` на `grant:<id>`, блокирует grant, меняет status/revoked_at/revoked_by, инкрементирует authorization_version/access_epoch, пишет audit и коммитит. Каждый ответ/чанк/экспорт проходит emit_gate в свежей READ COMMITTED транзакции под shared `pg_advisory_xact_lock_shared`, проверяя свежие grant/epoch/valid_period/scope; вызов внутри repeatable read/serializable snapshot отвергается (`stale_snapshot_emit_forbidden`); stale epoch/revoked grant → deny. Revoke ждёт активные emit-секции (shared lock), после commit новые emit невозможны. Остаточное сетевое окно между финальным gate commit и фактической отправкой байтов явно документировано и ограничено размером чанка/повторной проверкой; уже доставленные байты не отзываются. Owner/DBA bypass остаётся задокументированным threat (OB-15). Детали: `concurrency-contract.md`, `ADR/ADR-031-access-revocation-epoch.md`, `tests/test_access_revocation.py` (14 сценариев + concurrency), PG16 T08/T17.
