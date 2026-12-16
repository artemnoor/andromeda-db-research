# Расширяемость без разрушения модели

> Компоненты: `ext.vocabulary` (EXT-001), `ext.vocabulary_value` (EXT-002 + 7 словарных concepts), `ext.extension_definition` (EXT-003), `ext.typed_extension_value`, `ext.extension_relation`, `deferred.event` (EVT-001); контракт `contracts/extension-registration.json`; инварианты `INV-EXT-001/002`, `INV-REF-001`, `INV-ORG-005`, `INV-TMP-001`; гипотезы H12.1 (DEFER), H12.2/H12.3 (IMPLEMENT), H13.1 (IMPLEMENT), H13.2 (CONDITIONAL); ADR-016, ADR-027.

## 1. Комбинация механизмов

1. **Типизированное реляционное ядро** — канонические сущности/отношения/утверждения с CHECK/FK/транзакционными проверками; не заменяется EAV/JSONB.
2. **Управляемые справочники** — `ext.vocabulary` (key/version/scope/status/description) + `ext.vocabulary_value` (vocabulary_ref, code, label, description, ordinal, parent_value_ref, organization_scope_ref, valid_period, status + типизированные vocabulary-specific атрибуты: allowed_parent_value_refs, scope_kind, sensitive, assessment_kind, basis_kind). Восемь словарных понятий Stage 02 (`ORG-004`, `PRG-001`, `ADM-004/005/006/021`, `CUR-008`, `EXT-002`) используют общий технический механизм, но **семантически разделены** через `vocabulary_ref` и ограничения по `vocabulary_key`; это не объединение понятий.
3. **Реестр определений расширений** — `ext.extension_definition`: `extension_key`, `version`, `extension_kind` ∈ {entity_type, relation_type, property, reference_value, taxonomy, source_type, resource_type}; `definition` (границы), `conceptual_type` (для property), `unit`/`constraints`, `applies_to`, scope (global/organization), `status proposed/approved/rejected/archived`, `approved_by_decision_ref`, `valid_period`. Утверждение — только решением; неутверждённое определение не используется.
4. **Версионируемые схемы расширений** — version в `extension_definition`/`vocabulary`; published/approved версия неизменяема; изменение → новая версия; старые ссылки остаются на своей версии. Новое значение не меняет смысл существующих.
5. **Типизированные дополнительные свойства** — `ext.typed_extension_value`: extension_definition_ref (approved), owner component/row/version, ровно одно типизированное значение (`value_text/integer/decimal/boolean/date/ref/money/interval`) согласно `conceptual_type` (CHECK), `unit` при количестве, `valid_period`, `recorded_at`/`supersedes_ref`, provenance/decision, статус. CHECK «один типизированный столбец» и проверка типа/единицы (PG prototype T07). JSONB-контейнер не используется как замена типизации.
6. **Специализированные модули** — новые крупные области (компетенции, микрокредиты, мероприятия) — отдельный типизированный модуль с собственным контрактом/миграцией/ADR, а не записи в универсальном EAV. `ext.extension_relation` допускает только утверждённые типы отношений; не дублирует канонические связи; новое каноническое отношение → ADR/миграция.

## 2. Для каждого вида расширения

| Вид | Кто создаёт | Семантика | Тип | Проверка | Единицы | Отношения | Права | Версионирование | API | Поиск | Миграция |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Новый тип организации/подразделения (`reference_value`/справочник) | администратор расширений с `permission_grant`; утверждение — редакционное решение | определение + границы + `applies_to` vocabulary | code/label + allowed_parent_value_refs/scope_kind/sensitive per vocabulary_key | CHECK/registry + approved definition; parent type | не применимо | parent_value_ref/org relations; не universal hierarchical | RLS org/global; только admin утверждает | новая версия vocabulary/value | API отдаёт vocabulary_key+version+code | searchable by key/label; label change не ломает key | перенос в core только по критериям §4 |
| Новое свойство плана/сущности (`property`) | администратор/владелец организации | extension_definition с definition/conceptual_type/applies_to | один из типизированных типов + unit | approved decision; typed CHECK; owner scope | unit обязательна для quantity/decimal | owner_ref; не заменяет канонические FK | RLS по организации/модулю | версия определения и значения (valid/recorded) | API schema_version+key | в поисковый документ только через явную проекцию/регистрацию | миграция в колонку ядра по ADR |
| Новое отношение (`relation_type`) | администратор расширений | definition/applies_to/source-target types | типизированный endpoint ref + valid_period | approved; endpoint type; no core duplicate; acyclic rules | не применимо | `ext.extension_relation` | org scope/RLS | версия определения; экземпляры версионируемы | API relation query | в пути/граф только с явной проекцией | перенос в `core.org_relation`/specialized relation по ADR |
| Новая таксономия (`taxonomy`) | владелец таксономии/админ | purpose/publisher/scope/version | taxonomy/version/category (CLS-001..003) | categories code/ordinal/parent acyclic | не применимо | parent_category_ref в версии | public read; admin write | версия таксономии неизменяема | taxonomy_key/version | классификация через результат CLS-005 | миграция исторических классификаций Stage 04/05 |
| Новый источник (`source_type`) / ресурс (`resource_type`) | админ/модуль | definition/source registry | source_type code / resource_type code | approved registry; adapter version | не применимо | source/document/artifact | provenance restricted/public | версия справочника | API/ingestion | по типу/ключу | без изменения ядра |
| Новый модуль/сущность | архитектор + ADR | отдельная типизированная модель | собственные таблицы/контракты | собственные инварианты/тесты | по модели | явные контракты | отдельные права | миграции | отдельный API-контракт | отдельная проекция | полноценный Stage 05/06 |

## 3. Критерии перехода расширения в каноническое ядро

1. Подтверждено несколькими организациями/сценариями (не единичной локальной необходимостью) и требуется общим API/инвариантам/связям.
2. Появляются общие предметные ограничения/целостность, которые типизированное расширение выражает неуклюже/дорого.
3. Требуется участие в canonical release manifest/публичных контрактах/поиске/аналитике как первого класса.
4. Есть утверждённый ADR, миграция, тесты и обратная совместимость versioned views; перенос данных из `ext.typed_extension_value`/`extension_relation` в типизированные колонки/таблицы с проверкой.
5. Расширение не должно обходить/дублировать ядро; если дублирует — отклоняется/архивируется.

## 4. Расширяемость данных vs функциональности; границы

- **Данные:** новые значения справочников, новые типы подразделений/ресурсов, новые свойства/отношения с утверждённой семантикой — без изменения кода ядра (но API/валидаторы должны знать conceptual_type/applies_to).
- **Функциональность:** новый парсер/источник/модуль/алгоритм — требует разработки/тестов/ADR; H12.2/H12.3 не доказывают отсутствие затрат инженерного времени (H12.1 — недостаточно данных; JSONB не выбран).
- **Запрещено:** произвольные бессмысленные сущности/отношения без semantics/applies_to/decision; EAV/JSONB-контейнер как ядро; расширение, меняющее смысл существующих значений; обход CHECK/FK/прав; смешение 16/22 таксономий.

## 5. Проверки и ограничения

- Stage 02: `test_extensibility.py` (new unit type, typed/versioned property, relation type, source/resource type registry, unapproved negative, invalid kind, reference value metamorphic, no EAV/JSONB final choice); H12.2/H12.3 prototype evidence (local, not industrial).
- Stage 03: contract `extension-registration`; PG prototype T07 (proposed/unapproved rejected, approved requires decision, one typed column/type/unit enforced); guard `validate_extension_definition`/`validate_typed_extension_value`; mutation M15/M16 killed; validator `UNSUPPORTED_REPRESENTATION_KIND`/extension policy; negative tests.
- Ограничения: T45 (новый вуз); H12.1 DEFER; H12.2/H12.3 не покрывают затраты на новые модули/пользователей; реальный S10 UI не проверялся; RLS для org-scoped расширений — Stage 05; EVT-001 DEFERRED (не инстанцируется).


## 6. Stage 03.1 — усиленные ограничения типизированных расширений

Определение `ext.extension_definition` требует `extension_key`, `version`, `extension_kind`, `definition`, `applies_to` (существующие logical components, разделители |,;), `owner_scope` (`global` или `organization:<ref>`), `cardinality` (`1/0..1/1..*/0..*`), `conceptual_type` для property, `unit` + `unit_policy` (`fixed`/`from_allowed_set`) для integer/quantity/decimal/money, `core_conflict=false` (запрет переопределения/дублирования core и зарезервированных имён), `canonical_payload_digest`, статус и решение утверждения/архивации. Утверждённое определение immutable (изменение — новая версия); переходы proposed→approved/rejected и approved→archived; архивное/неутверждённое/отклонённое нельзя использовать для новых значений; duplicate key+version same digest — replay, different digest — `duplicate_extension_version`. `ext.typed_extension_value` проверяет approved/not archived, `owner_component` в `applies_to`, ровно одну типизированную колонку по conceptual_type, unit (обязателен и совпадает с fixed unit), valid_period, decision/provenance, cardinality (single-valued active duplicate запрещён; новая версия может supersedes), duplicate active value; JSONB/EAV-контейнер не используется. `ext.extension_relation` проверяет approved relation_type, endpoint types, cardinality, отсутствие дублирования core-семантики. Детали: `contracts/extension-registration.json` 1.1.0, `tests/test_extensions.py`, PG16 T07, mutation M15/M16.
