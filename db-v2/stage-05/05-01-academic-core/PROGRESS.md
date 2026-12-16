# Stage 05.1 — PROGRESS

| Блок | Статус | Результат | Доказательства |
| --- | --- | --- | --- |
| M0 — входной контроль | PASS | SHA/версии/checksums проверены; PG 16.12 изолирован; `core043.py` и `independent043.py` воспроизведены | `evidence/m0-input-control.md`, `raw-results/m0/` |
| M1 — физический фундамент | PASS | `0001_foundation`: схемы gov/ing/idn/prv, guard окружения/БД/маркера/PG16.12, temporal/provenance/auth/idempotency; pytest M1 4 passed | `backend/db_v2` (product), `raw-results/m1/` |
| M2 — организационное ядро | PASS | `0002_org_core`: organization/external_organization/org_unit/campus/designation/typed org_relation/joint_agreement/campus_organization; временные циклы + advisory lock; pytest M2 3 passed (вкл. конкурентный A→B/B→A) | `backend/db_v2` (product), `raw-results/m2/` |
| M3 — академические программы | PASS | `0003_academic`: taxonomy/version/category, classifier_entry, education_standard, direction, program/profile/implementation, program_owner/unit/implementation_unit/campus/participant/relation; неизвестные значения; joint-программа/реализация; pytest M3 3 passed | `backend/db_v2` (product), `raw-results/m3/` |
| M4 — идентичность и история | PASS | `0004_identity_provenance`: external_identifier классификация new/reuse/overlap/review; match/confirm; merge/split/unmerge/rename/recode + redirects; `prv.version_catalog`; `accepted_fact` receipt без accepted_value, digest от сохранённой версии, claims/scope/decision; temporal valid/known/unknown/open/retro; конкурентный merge; pytest M4 3 passed | `backend/db_v2` (product), `raw-results/m4/` |
| M5 — импорт и первый выпуск | PASS | `0005_publication` + `adapters/bmstu.py`: реальный академический срез МГТУ (410 строк → 389 канонических объектов, 21 quarantined, 2 таксономии 16/22, 390 external ID, round-trip 0 ошибок); v1 реальный выпуск; v2 с контролируемыми изменениями; конкурентная активация, rollback, retract, историческое чтение; pytest M5 4 passed | `backend/db_v2` (product), `raw-results/m5/` |
| M6 — интеграционные испытания и приёмка | PLANNED | — | — |

## M0 — входной контроль (выполнено)

- Research worktree: `D:\andromeda-stage05-research`, ветка `db-v2/stage-05-physical-implementation`, HEAD `49935b7e229d0e0b28e0c9fad668b2a23b7f28e2`.
- Product clone: `D:\andromeda-product-stage05`, ветка `db-v2/physical-implementation`, HEAD `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (совпадает с сохранённой проверенной ревизией; remote HEAD GitHub `70d780f…`).
- Проверенные версии: Python 3.11.9; SQLAlchemy 2.0.36; Alembic 1.14.0; psycopg 3.3.4; pytest 8.3.4; PostgreSQL 16.12 (`server_version_num=160012`).
- Контрольные суммы Stage 02/03/04: 144/144, 191/191, 179/179 — 0 ошибок.
- Публичный корпус МГТУ: 22 024 JSONL-записи, 29 файлов; академический срез выбранных семейств: 1 university, 77 departments, 53 directions, 152 educational_programs, 127 program_offerings; 21 offering без `educational_program_key` (кандидаты в карантин); 57 пар дублирующихся кодов программ; 16/22 taxonomy источники доступны.
- Критические проверки Stage 04.3: `core043.py` exit 0 (manifest `056017afd29f1f5901a342e4829ed35ce5a7abe80609465b3efecee59e37cff2`, 0 строк universal fact_version), `independent043.py` exit 0.
- История Stage 02 `333/334` из-за изменившегося XLSX ИТМО сохранена без подмены артефакта; Stage 02/03 артефакты не изменялись.
- Ограничение: незакоммиченные изменения в `D:\andromeda-stage04-lab\fresh-49935b7\db-v2\stage-04\raw-results\{core043,recovery043}.json` пользовательские; не затрагивались; проверки запускались во временной копии.
