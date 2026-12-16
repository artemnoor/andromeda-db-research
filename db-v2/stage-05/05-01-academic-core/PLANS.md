# Stage 05.1 — PLANS

Протокол: INSPECT → PLAN → IMPLEMENT → TEST → REVIEW → FIX → COMMIT.
Область: первая физическая часть Andromeda DB 2.0 (академическое ядро, организационное ядро, идентичность, происхождение, права, публикация, импорт МГТУ).

## Входные зависимости

- Research: `artemnoor/andromeda-db-research`, ветка `db-v2/stage-05-physical-implementation`, база `49935b7e229d0e0b28e0c9fad668b2a23b7f28e2` (Stage 04.3).
- Product: `artemnoor/andromeda`, ветка `db-v2/physical-implementation`, база `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`).
- PostgreSQL 16.12 (checked `server_version_num = 160012`), Python 3.11.9, SQLAlchemy 2.0.36, Alembic 1.14.0, psycopg 3.3.4, pytest 8.3.4.
- Нормативные источники: Stage 02 `domain-model.json`, `semantic-contract.md`, `business-invariants.csv`, `temporal_identity.py`; Stage 03 `logical-model.json`, `contracts/*.json`, `invariant-enforcement.csv`; Stage 04.3 `implementation-roadmap.md`, `implementation-readiness.csv`, `GO-NO-GO.md`, `FINAL_REVIEW.md`, `experimental-schema/runtime/*`, `adapters/academic043.py`, `tests/core043.py`, `tests/independent043.py`.

## Блоки

### M0 — входной контроль
- Зависимости: доступ к локальным/удалённым репозиториям, PostgreSQL 16.12, Python.
- Компоненты: git status/HEAD обоих репозиториев, обзор 17 миграций/ORM продукта, версии Python/SQLAlchemy/Alembic, изолированный кластер PG16.12, контрольные суммы Stage 02/03/04, воспроизведение `core043.py` и `independent043.py` во временной копии.
- Результат: `evidence/m0-input-control.md`, `raw-results/m0/*`.
- Тесты: `core043.py` exit 0 (manifest `056017af…`, 0 строк universal fact_version), `independent043.py` exit 0; checksums 144/191/179 без ошибок; `server_version_num=160012`.
- Завершение: зафиксированы SHA, версии, результаты; пользовательские изменения в `fresh-49935b7` не затронуты.

### M1 — физический фундамент
- Зависимости: M0.
- Компоненты продукта `backend/db_v2/`: отдельная цепочка Alembic `0001_foundation`; `db2_meta.environment` маркер; guard окружения/БД/версии PG; схемы `gov`, `ing`, `idn`, `prv`; канонические UUID; базовые таблицы/функции прав (actor/role/permission/grant/server_session/access_epoch/emit_gate), минимальный provenance (source→artifact→document→edition→locator→observation→claim→evidence), temporal helpers (half-open, unknown ≠ open), idempotency/outbox база; SQLAlchemy-модели и конфигурация подключения.
- Результат: воспроизводимый `alembic upgrade head` с нуля на изолированной БД, отказ при небезопасной цели, RLS default-deny, прямой SQL прикладных ролей запрещён.
- Обязательные тесты: миграция с нуля/повтор, guard отказа, temporal flags, fail-closed session/permission/scope/valid_period, idempotency rollback/conflict, provenance chain.
- Завершение: тесты M1 PASS на PG16.12; отчёт и коммит.

### M2 — организационное ядро
- Зависимости: M1.
- Компоненты: `core.organization`, `core.external_organization`, `core.org_unit(+type)`, `core.campus`, `core.entity_designation`, `core.org_relation` (типизированные, не parent_id), `core.joint_agreement(+version/participant)`, `core.campus_organization`; append-only версии с provenance; цикл `administrative_subordination` с учётом времени и advisory-lock сериализацией; unknown target; несколько подразделений/кампусов/организаций; исторические наименования.
- Результат: операции создания/версий/отношений/соглашений; запрет self-loop/циклов в пересекающийся период; допустимые непересекающиеся исторические цепочки; конкурентные A→B и B→A не оставляют цикл.
- Обязательные тесты: семантика Stage 02 ORG-*; конкурентный цикл на двух реальных соединениях; неизвестное подчинение; совместная программа; исторические имена/смена принадлежности.
- Завершение: тесты M2 PASS; коммит.

### M3 — академические программы
- Зависимости: M1, M2.
- Компоненты: `cls.taxonomy/taxonomy_version/taxonomy_category` (лес без циклов, 16/22 раздельно), `prg.classifier_entry`, `prg.education_level/study_form` справочники, `prg.direction`, `prg.education_standard`, `prg.program`, `prg.profile`, `prg.implementation`, `prg.program_owner`, `prg.program_unit`, `prg.implementation_unit`, `prg.implementation_campus`, `prg.implementation_participant`, `prg.program_relation`; направление ≠ программа, код не глобальный ID, несколько реализаций, неизвестный стандарт/форма/язык/кампус, год набора.
- Результат: типизированная академическая цепочка и версии; нормативные точки связи для 05.2/05.3; циклы таксономии и successor-отношений запрещены с учётом периодов.
- Обязательные тесты: одинаковые коды в разных организациях/предметных областях; несколько реализаций; смена реализации без смены ID программы; неизвестные значения не равны 0/false; joint только с соглашением/участниками/документом; цикл taxonomy; FK/closure.
- Завершение: тесты M3 PASS; коммит.

### M4 — идентичность и история
- Зависимости: M1–M3.
- Компоненты: `idn.identity`, `idn.identity_redirect`, `idn.external_identifier`, `idn.identity_match(+evidence)`, `idn.identity_change(+source/target)`, `prv.accepted_fact` (квитанция canonical refs+digest, без accepted_value), `prv.version_catalog` (представление над владельцами), temporal queries (valid/recorded/known, half-open, unknown, retro correction, multi-segment), merge/split/unmerge/rename/recode.
- Результат: scoped external ID с классификацией пересечений периодов; merge/split/unmerge/lineage; unmerge сохраняет последующие правки target; исторические ссылки восстанавливаются; квитанция проверяет canonical версию/субъект/предикат/область/тип/digest/доказательство/решение; recorded_at ≠ commit (ограничение зафиксировано).
- Обязательные тесты: 10 сценариев идентичности (код-дубли, reuse, пересечение периодов, несуществующие, self, конкурентный merge, цикл, изменение после merge, unmerge после независимых правок, исторические ссылки); 10 сценариев квитанции/темпоральности; конкурентный merge на двух соединениях.
- Завершение: тесты M4 PASS; коммит.

### M5 — импорт реальных данных и первый выпуск
- Зависимости: M1–M4.
- Компоненты: адаптер `backend/db_v2/andromeda_db2/adapters/bmstu.py`; импорт академического среза МГТУ (universities, departments, directions, educational_programs, program_offerings, taxonomy 16/22) с pinned SHA; provenance/observation/claim/quarantine; идемпотентность/конфликтующий повтор; round-trip; `pub.release/release_manifest_entry/release_validation/release_activation/publication_event/outbox`; доверенная версионируемая политика состава; первый выпуск реальных данных МГТУ; второй выпуск с контролируемым изменением наименования/подразделения/реализации; rollback/retry/retract/историческое чтение.
- Результат: реальный импорт в изолированную БД, counts reconciliation, 21 quarantined offering (missing program), explicit unknown standard/form/language/campus; release v1/v2; v1 воспроизводим после v2.
- Обязательные тесты: полный срез, повторный импорт, конфликт идентичности/повтора, карантин, round-trip, неполный/повреждённый/несовместимый выпуск, конкурентная активация, изменение после проверки, rollback, историческое воспроизведение.
- Завершение: тесты M5 PASS; коммит.

### M6 — интеграционные испытания и приёмка
- Зависимости: M0–M5.
- Компоненты: полный pytest-набор A–G на PG16.12; backup/pg_dump/restore первого выпуска; независимый критический проход; сырые результаты; документация приёмки (`physical-model.md`, ERD, mapping/inventory/invariants/access/matrix/import-report/release-verification/test-results/defects/limitations/GO-NO-GO/ADR/REPRODUCE`), обновление PROJECT_STATE/DECISIONS/OPEN_QUESTIONS.
- Результат: подтверждённые критерии PASS/FAIL/PARTIAL/BLOCKED; отсутствие известных критических дефектов реализованной области; зависимости 05.2/05.3 зафиксированы.
- Обязательные тесты: A развёртывание; B предметная целостность; C идентичность; D provenance; E безопасность; F публикация; G импорт/восстановление; реальные конкурентные соединения; состояние БД после commit/rollback.
- Завершение: итоговые тесты PASS, коммиты, публикация веток, итоговый отчёт; Stage 05.2 не начинается.

## Ограничения и запреты

Production не затрагивается; существующий backend/frontend не подключается; миграции DB 1.0 не изменяются; секреты/пароли не публикуются; приватные дампы не коммитятся; версии PG проверяются; известные ограничения (T45, S15–S19, S17, S19, taxonomy-22 historical migration, production parity, commit visibility window) остаются открытыми.
