# Stage 05.1 — PROGRESS

| Блок | Статус | Результат | Доказательства |
| --- | --- | --- | --- |
| M0 — входной контроль | PASS | SHA/версии/checksums проверены; PG 16.12 изолирован; `core043.py` и `independent043.py` воспроизведены | `evidence/m0-input-control.md`, `raw-results/m0/` |
| M1 — физический фундамент | PASS | `0001_foundation`: схемы gov/ing/idn/prv, guard окружения/БД/маркера/PG16.12, temporal/provenance/auth/idempotency; pytest M1 4 passed | `backend/db_v2` (product), `raw-results/m1/` |
| M2 — организационное ядро | PASS | `0002_org_core`: organization/external_organization/org_unit/campus/designation/typed org_relation/joint_agreement/campus_organization; временные циклы + advisory lock; pytest M2 3 passed (вкл. конкурентный A→B/B→A) | `backend/db_v2` (product), `raw-results/m2/` |
| M3 — академические программы | PASS | `0003_academic`: taxonomy/version/category, classifier_entry, education_standard, direction, program/profile/implementation, program_owner/unit/implementation_unit/campus/participant/relation; неизвестные значения; joint-программа/реализация; pytest M3 3 passed | `backend/db_v2` (product), `raw-results/m3/` |
| M4 — идентичность и история | PASS | `0004_identity_provenance`: external_identifier классификация new/reuse/overlap/review; match/confirm; merge/split/unmerge/rename/recode + redirects; `prv.version_catalog`; `accepted_fact` receipt без accepted_value, digest от сохранённой версии, claims/scope/decision; temporal valid/known/unknown/open/retro; конкурентный merge; pytest M4 3 passed | `backend/db_v2` (product), `raw-results/m4/` |
| M5 — импорт и первый выпуск | PASS | `0005_publication` + `adapters/bmstu.py`: реальный академический срез МГТУ (410 строк → 389 канонических объектов, 21 quarantined, 2 таксономии 16/22, 390 external ID, round-trip 0 ошибок); v1 реальный выпуск; v2 с контролируемыми изменениями; конкурентная активация, rollback, retract, историческое чтение; pytest M5 4 passed | `backend/db_v2` (product), `raw-results/m5/` |
| M6 — интеграционные испытания и приёмка | PASS | полный набор A–G на PostgreSQL 16.12: deploy/reproducibility/guard, domain integrity, identity, provenance, security (matrix/RLS/direct SQL/revocation/epoch/pooling/joint), publication (closure/policy/corruption/immutability/race/rollback/retract/history), import repeat/conflict/quarantine/roundtrip, `pg_dump`/`pg_restore` первого выпуска; **25 passed / 0 failed / 0 skipped** (117.72 s); все обязательные документы, ADR, CSV/ERD, raw-results/evidence; итоговое решение CONDITIONAL GO (изолированный контур), NO-GO production | `backend/db_v2` (product), `raw-results/m6/`, `evidence/`, `GO-NO-GO.md` |

## M0 — входной контроль (выполнено)

- Research worktree: `D:\andromeda-stage05-research`, ветка `db-v2/stage-05-physical-implementation`, HEAD `49935b7e229d0e0b28e0c9fad668b2a23b7f28e2`.
- Product clone: `D:\andromeda-product-stage05`, ветка `db-v2/physical-implementation`, HEAD `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (совпадает с сохранённой проверенной ревизией; remote HEAD GitHub `70d780f…`).
- Проверенные версии: Python 3.11.9; SQLAlchemy 2.0.36; Alembic 1.14.0; psycopg 3.3.4; pytest 8.3.4; PostgreSQL 16.12 (`server_version_num=160012`).
- Контрольные суммы Stage 02/03/04: 144/144, 191/191, 179/179 — 0 ошибок.
- Публичный корпус МГТУ: 22 024 JSONL-записи, 29 файлов; академический срез выбранных семейств: 1 university, 77 departments, 53 directions, 152 educational_programs, 127 program_offerings; 21 offering без `educational_program_key` (кандидаты в карантин); 57 пар дублирующихся кодов программ; 16/22 taxonomy источники доступны.
- Критические проверки Stage 04.3: `core043.py` exit 0 (manifest `056017afd29f1f5901a342e4829ed35ce5a7abe80609465b3efecee59e37cff2`, 0 строк universal fact_version), `independent043.py` exit 0.
- История Stage 02 `333/334` из-за изменившегося XLSX ИТМО сохранена без подмены артефакта; Stage 02/03 артефакты не изменялись.
- Ограничение: незакоммиченные изменения в `D:\andromeda-stage04-lab\fresh-49935b7\db-v2\stage-04\raw-results\{core043,recovery043}.json` пользовательские; не затрагивались; проверки запускались во временной копии.

## M6 — интеграционные испытания и приёмка (выполнено)

- Полный pytest на PostgreSQL 16.12: **25 passed / 0 failed / 0 skipped** за 117.72 s.
- M6 A развёртывание: две чистые БД с совпадающим SHA-256 отпечатком схемы, повторный Alembic no-op, guard
  (production/имя/не-loopback), `deploy_isolated.py` (deploy + repeat + guard).
- M6 B–D: domain integrity, identity concurrency/split/unmerge, provenance receipts/scope/idempotency,
  temporal contradictions/invalid intervals/no universal fact store.
- M6 E безопасность: полная матрица fail-closed, прямой SQL 42501 для 5 ролей, pool/client claims,
  межорганизационная изоляция, отзыв grant + stale epoch, историческое чтение, совместная программа/соглашение,
  `authorize_joint`.
- M6 F публикация: неполный манифест, ссылочная не замкнутость, неизвестная политика, повреждение
  манифеста/версии с обходом триггеров, `verify_release.valid=false`, активация отклоняет повреждение.
- M6 G импорт/восстановление: реальный импорт, replay, конфликт digest, подмена pinned-файла,
  `pg_dump`/`pg_restore` первого выпуска с проверкой digest/entries/verify/активации после restore.
- Документация: `README.md`, `physical-model.md`, `physical-erd.mmd`, `migration-inventory.csv`,
  `physical-mapping.csv`, `invariant-verification.csv`, `access-matrix.csv`, `import-report.md`,
  `release-verification.md`, `test-results.md`, `defects-and-fixes.csv`, `remaining-limitations.md`,
  `GO-NO-GO.md`, `REPRODUCE.md`, `ADR/` (ADR-001…007), `raw-results/m6/`, `evidence/physical-inventory-summary.json`.
- Решение: **CONDITIONAL GO** для изолированного контура Stage 05.1; **NO-GO** для production и Stage 05.2/05.3.

## Stage 05.1.1 — remediation после независимого аудита (2026-12-17)

- Независимый аудит `8b179039ef55f6ce20a91ba5f6bb8393d03c1093` подтвердил 19 дефектов (F-01…F-19);
  прежняя самооценка CONDITIONAL GO признана недействительной как основание для приёмки.
- Product: ветка `db-v2/physical-implementation`, коммит `91ea1b6bb0a4df5ab4060fc0755f631302c85037`
  (новая forward-only миграция `0006_remediation`; `0001…0005` неизменны); fresh clone:
  **43 passed / 0 failed / 0 skipped** на PostgreSQL 16.12 (377.85 s), 0 skipped.
- Реальный импорт: 1459 claims / 1459 evidence links / 1459 accepted_fact receipts, 0 NULL
  organization_id; два чистых импорта дают одинаковый manifest_digest
  `64649932adf3960ca9fce137d9bdbef3fff1417da90767047a9f7674cc243fb0`; benchmark >10k entries —
  validate `3.32 → 5.05 → 13.08 s` для 1479 → 3479 → 10479.
- Пакет remediation: [`remediation/`](remediation/README.md) — матрица 26 находок
  (19 FIXED, 2 REFUTED_DOCUMENTED, 3 ACCEPTED_LIMITATION, 2 BLOCKED_EXTERNAL), отчёты, raw-results,
  evidence. Решение: **NO self-GO**, результат передан независимой re-audition
  ([`remediation/GO-NO-GO.md`](remediation/GO-NO-GO.md)); production NO-GO, Stage 05.2/05.3 не начинались.

## Stage 05.1.2 · 2026-12-18

Исходный product 91ea1b6, research 69530c7 и повторный аудит 2254934. В обеих рабочих ветках codex/stage-05-1-2 подготовлены изменения только для академического контура. Product ebcd50f включает 0007_integrity и 0008_quarantine. Сохранены 12 Git-объектов SQL и Alembic ревизий 0001–0006. Область проверки — локальный PostgreSQL 16.12. Решение о приёмке остаётся за отдельным аудитом.

Итог Stage 05.1.2. На чистом клоне ebcd50f прошли 67 продуктовых и 21 дополнительная проверка. Сверены 7 395 записей v1 и 1 459 цепей на новом импорте МГТУ. В матрице 14 PASS и 7 PARTIAL. Ожидается независимый аудит. Production и Stage 05.2/05.3 закрыты. [Пакет проверки](remediation-02/README.md).

## Независимая приёмка 05.1.2 · 2026-12-18

**NO-GO** для приёмки ebcd50f, 05.2, 05.3 и производства. На PostgreSQL 16.12 обычный запуск дал 66/67, с M1 в начале 67/67, дополнительные проверки 21/21. Матрица 13 PASS, 5 PARTIAL, 3 FAIL. Подтверждены конфликт смежных периодов и изменение результата завершённого импорта. [Пакет](independent-audit-02/README.md) включает проверку 34 находок, парные измерения, прототип Campus и контрпримеры. Следующий шаг — исправления и независимая перепроверка.

## Stage 05.1.3 · 2026-12-18

Product [b66b6b6](https://github.com/artemnoor/andromeda/tree/b66b6b69f4e9d73db89c6b7ddc5efdd67da537f0/backend/db_v2) от ebcd50f, research от ed6f126. В обеих копиях ветка codex/stage-05-1-3. Новые миграции 0009_contracts и 0010_snapshot, исходные 0001–0008 сохранены. Введены дата выпуска, доказательство видимого состава, неизменяемые попытки импорта и адаптеры публикации. Проверены закреплённая выборка МГТУ, синтетические Campus и 30 вузов. Изменения не затрагивают DB 1.0, production или старые аудиты. [Ревью](evolution-03/review.md) · [матрица](evolution-03/acceptance.csv) · [воспроизведение](evolution-03/reproduce.md).

Чистый клон b66b6b6 на PostgreSQL 16.12 прошёл 4 × 84 и 21 дополнительную проверку. Самооценка 15 PASS, 6 PARTIAL, 0 FAIL. Следующий шаг — независимая приёмка с особым вниманием к V/K, авторизации партнёров, статистике крупных новых выпусков, миграциям и завершённым импортам.

## Уточнение 05.1.3 · 2026-12-18

В [hardening-03](hardening-03/TASK_STATE.md) воспроизведены нарушения дат участия и отработаны повтор импорта после сбоя, материализация целей split, согласование ORM с DDL и физическое восстановление. Предыдущий аудит сохранён.

[Итог доработки 0011](hardening-03/README.md) для [product 8000cce](https://github.com/artemnoor/andromeda/tree/8000cceb80313efd7324dd07d828f34fe60b23e0/backend/db_v2). На чистом клоне прошли четыре порядка по 96 тестов, 21 проверка из прежней приёмки, два варианта восстановления импорта и лабораторный PITR. Самооценка 18 PASS и 3 PARTIAL. Передача на независимую проверку рекомендована. Открыты AC-09, AC-10 и AC-21 в обозначенных границах.

## Независимая приёмка 05.1.3 · 2026-12-20

В чистых клонах 8000cce / 3faa5d6 повторены штатные тесты и обнаружены дополнительные ошибки при повторе импорта, разделении, привязке решения и подключении типов. Подготовлена новая миграция 0012 с журналом фактических изменений, типизированными записями и общими проверками выпусков. [Рабочая запись](acceptance-03/TASK_STATE.md).

Повтор на чистых fixes завершён во всех четырёх порядках по 96 проверок. В рамках [независимой приёмки](acceptance-03/TASK_STATE.md) дополнительно воспроизведены нарушения при устаревшем снимке, проверены повтор МГТУ по 66 таблицам и раздельные фазы добавления новых типов.

Два дополнительных отказа при повторной регистрации и перекодировке внешнего номера на устаревшем снимке устранены. Включены смешанные контракты, автоотражение зарегистрированных таблиц в Alembic и проверка восстановления старого Campus совместно с новым доменом. При профилировании выявлена регрессия выбора плана. См. [подробности](acceptance-03/TASK_STATE.md).

Завершены две независимые проверки изменений. Повтор естественного ключа и точность дробной границы проверены до и после исправления. Для повторной приёмки добавлены отрицательные испытания сверки результатов, в том числе смешение ревизий и пропуски тестов. [Текущий статус](acceptance-03/TASK_STATE.md).

Сборка 884eff8 проверена на пакетной обработке входов и 64 новых типах. После отключения адаптера от журнала закрытие операции отклоняется. После повторного присоединения подтверждаются 11 472 повторных использования. Первый новый тест прерывания обращался к локатору в наблюдении, исправлен на ссылку через фрагмент. Прошли все 23 проверки восстановления и жизненного цикла из этой серии, 42 проверки деклараций, загрузки и публикации, а также [тест установки](acceptance-03/test_wheel.py).

На первой публикации 884eff8 / 8296fc6 прошли инвентаризация, проверки ролей, сборка wheel с обновлением базы и отбраковка неполных результатов. Дополнительно доработаны большие числа, отображение заголовков нескольких таблиц и разрешение временных ссылок. Целевой повтор на 118f6c1 начат после клонирования обоих репозиториев с GitHub.

Пройдена предварительная проверка дополнительного испытания на двух малых организациях. В основной серии планируется сверять манифесты с полным снимком в обе стороны и сопоставлять каждый активный digest с результатом валидации. Идут четыре независимых прогона 172 тестов.

AC-21 расширен сценарием из двух таблиц с одинаковыми кодами. Проверены повтор в обратном порядке, сохранение исходного кода, точной цены, привязка свидетельств и выгрузка. В [независимом ревью](acceptance-03/final-review.md) добавлены ещё две оси проверки этого инкремента.

На 0012 воспроизведены блокировка установки читателем и открытие всех 12 таблиц ради одной версии. В 0013 на фикстуре пройдены оба сценария, отказ обновления при отсутствии строки, восстановление и повтор. На рабочей версии также проверена регистрация 256 типов и публикация с данными каждого.

На чистой 0012 обнаружены четыре падения при именах x, v и t в типизированной записи. Проверка трёх разнесённых по времени версий выявила ошибку для партнёров, названий и редакций классификатора. После исправления выполнены профильные проверки. Идут проверки обновления и неизменности доказательств.

В 08ca682 появился контролируемый переход от существующей таблицы к очередной версии типа. Испытана библиотека из четырёх исходных объектов и пяти после исправления с добавлением. Сохранены девять версий. В целевой серии пройдены 39 тестов, включая повтор под двумя RunWriter и отказ подмены квитанций.

Получен одинаковый digest в четырёх сборках 10 479 строк на 08ca682. Медианы загрузки 23,598 с построчно, 10,135 с пакетом. При дозагрузке отдельного файла исходный SDK требовал полную поставку или ручную замену кода ссылкой. На рабочем изменении пройдены восемь проверок формата и предварительная проверка команды из руководства.

В 0013 при первой загрузке 1 024 элементов до ANALYZE повторено 1 049 600 чтений кортежей. Смена первой колонки одного из индексов устранила лишь часть лишней работы. После добавления частичного индекса для исторических строк с пустым subject_ref пройдены 13 профильных проверок, ещё 20 тестов подтверждения прав и импорта и 40 проверок SDK. Результаты промежуточного профилирования сохранены в [manifest-profile.json](acceptance-03/initial/manifest-profile.json).

Для Campus описаны два типа, штатными средствами подготовлен второй формат услуги. В рабочем опыте подтверждены 20 квитанций, три повтора завершённых загрузок и сохранность обоих академических составов. Отдельная программа дополнения фиксируется до публикации результатов.
