# План remediation Stage 05.1.1

## Принципы

1. Не менять `0001_foundation…0005_publication`; вся DDL-часть — новая forward-only миграция
   `0006_remediation`. Источник истины — SQL-миграции; ORM-модели и `schema-contract.json`
   отражают таблицы/колонки и отдельные ограничения с явными SQL-managed исключениями.
2. Для каждой находки: **REPRODUCE → ROOT CAUSE → FIX → REGRESSION → REVIEW → COMMIT**.
3. Оригинальные артефакты и тесты независимого аудита не переписываются; новые постоянные
   регрессионные тесты живут в product (`backend/db_v2/tests/test_remediation_*.py`).
4. Только одноразовый локальный PostgreSQL 16.12 и синтетические fixtures / одобренный
   публичный bundle МГТУ; production не опрашивается; секреты и локальные пути не публикуются.
5. Не объявлять финальный GO: итог передаётся независимой re-audition; production остаётся
   NO-GO, Stage 05.2/05.3 не начинаются.

## Фазы

| Фаза | Содержание | Критерий завершения | Артефакт |
| --- | --- | --- | --- |
| M0 baseline | Воспроизведение 25 исходных product тестов и 17 audit тестов на исходном коммите `8d1da8f…` | 25/25 и 17/17 PASS на исходном коде | `raw-results/baseline-product25.txt`, `raw-results/baseline-audit17.txt` |
| P1 publication security | F-01, F-02, F-03, F-04, F-08, F-18: coverage contract, полный scope, дедупликация references, temporal/duplicate-version проверки, конкурентность/идемпотентность/отзыв | Иностранные компоненты отклоняются; все маршруты проверяют полный scope; full/bounded контракт; race/lock tests PASS | `0006_remediation.sql`, `test_remediation_publication.py`, `test_remediation_concurrency.py` |
| P2 access/provenance/identity | F-05, F-06, F-07, F-09, F-15, F-16, F-17: канонические владельцы, grant/revoke boundaries, receipt integrity, unmerge effective_at, split/recode/checked reads, lock keys/lease, provenance organization_id и backfill | Все негативные сценарии дают `permission_denied`/`scope_mismatch`/`invalid_*`; позитивные пути с правами всех сторон проходят | `test_remediation_security.py`, `test_remediation_concurrency.py`, `test_remediation_migration_upgrade.py` |
| P3 import/reproducibility | F-10, F-11, F-12, F-19: LF git-blob hashes, канонизация CRLF, deterministic UUID, claims/evidence/receipts в реальном импорте, переносимость тестов | LF/CRLF/tamper проверки; два fresh import с одинаковым digest; receipts/цепочка 1459/1459/1459; fresh clone PASS | `test_remediation_import_repro.py`, `raw-results/import-migration-evidence.json` |
| P4 schema/ORM/performance | F-13, F-14, REFUTED-01/02: parity-контракт ORM/DDL, autogenerate filter, индексы и set-based оптимизации, benchmark >10k entries | parity diff пуст; `create_all` запрещён; validate/activate в бюджете; 10479 entries PASS; документация исправлена | `test_remediation_orm_contract.py`, `test_remediation_performance.py`, `raw-results/benchmark-f14.json` |
| P5 docs/evidence | Матрица 26 находок, отчёты, санитизация, fresh clone, коммиты/публикация веток | 26/26 строк, 43/43 тестов на fresh clone; research product SHA совпадает | `remediation/`, коммит product `91ea1b6…`, research docs commit |

## Матрица приёмки (сводно)

- F-01…F-19: исправлено 19/19, каждое имеет regression test (см. `remediation-matrix.csv`).
- REFUTED-01/02: исправлены формулировки и приведены измеренные доказательства; см.
  `regression-results.md` и `remaining-limitations.md`.
- KL-01…KL-03: сохранены как явные ограничения/известные риски без ложного закрытия.
- BLOCKED-01/02: остаются внешними блокерами; локальный pg_dump/pg_restore PASS не выдается
  за production PITR/RPO/RTO; T45/реальное соглашение остаётся OPEN.

## Порядок повторной проверки

1. Независимый аудитор проверяет product `91ea1b6…`: foreign components rejected, required
   orgs complete, completeness/coverage/temporal, ORM parity, fresh LF import, two fresh
   imports digest equality, receipts/provenance chain, concurrency/revocation/idempotency,
   migration 0005→0006 upgrade with report, benchmark >10k.
2. Проверяет, что `0001…0005` не изменены, `main` не затронут, production не опрашивался,
   локальные пути/секреты не опубликованы.
3. Только после re-audition возможно отдельное решение по Stage 05.1 / 05.2 / production.
