# PROGRESS — Stage 05.1.1 remediation

| Фаза | Статус | Результат | Доказательство |
| --- | --- | --- | --- |
| M0 baseline (product 25) | DONE | 25 passed / 0 failed / 0 skipped на исходном коде `8d1da8f…` | `raw-results/baseline-product25.txt` |
| M0 baseline (audit 17) | DONE | 17 passed / 0 failed / 0 skipped на исходном коде (подтверждает дефекты) | `raw-results/baseline-audit17.txt` |
| P1 publication (F-01…F-04, F-08, F-18) | DONE | 0006 publication contract; foreign rejected; complete required orgs; full/bounded; joint references; race/lock/idempotency/re-auth | `test_remediation_publication.py`, `test_remediation_concurrency.py`; 43/43 product suite |
| P2 security/provenance/identity (F-05, F-06, F-07, F-09, F-15, F-16, F-17) | DONE | canonical owner auth, grant/revoke boundaries, receipt integrity, unmerge effective_at, split/recode/checked reads, lock keys/lease, provenance org/backfill | `test_remediation_security.py`, `test_remediation_concurrency.py`, `test_remediation_migration_upgrade.py` |
| P3 import/reproducibility (F-10, F-11, F-12, F-19) | DONE | LF pinned hashes, CRLF normalization/lone CR rejection, deterministic UUIDs, real import receipts 1459, two fresh imports same digest | `test_remediation_import_repro.py`, `raw-results/import-migration-evidence.json` |
| P4 ORM/performance (F-13, F-14, REFUTED-01/02) | DONE | schema-contract/autogen/parity test; indexes + set-based optimization; 10479 entries benchmark | `test_remediation_orm_contract.py`, `test_remediation_performance.py`, `raw-results/benchmark-f14.json` |
| Migration upgrade 0005→0006 | DONE | Upgrade with data succeeds; backfill report rows recorded; immutability triggers re-enabled; legacy coverage marked `legacy_undeclared` | `test_remediation_migration_upgrade.py`, `raw-results/import-migration-evidence.json` |
| Full product suite (43 tests) | DONE | 43 passed / 0 failed / 0 skipped on fresh clone `91ea1b6…`, PostgreSQL 16.12, 377.85 s | `raw-results/final-product43.txt`, `evidence/fresh-clone-verification.json` |
| Historical audit suite on remediation | DONE (expected) | 1 passed / 16 failed; все падения объяснены как фиксация старого дефектного поведения/отсутствие новых обязательных receipts/грантов | `raw-results/audit17-on-remediation.md` |
| Документация 26 находок | DONE | 26 строк матрицы (19 FIXED, 2 REFUTED_DOCUMENTED, 3 ACCEPTED_LIMITATION, 2 BLOCKED_EXTERNAL) | `remediation-matrix.csv`, `evidence/test-coverage-map.json` |
| Публикация product ветки | DONE | `db-v2/physical-implementation` → `origin` (`91ea1b6…`), без merge в `main` | `evidence/product-commit.json` |
| Публикация research ветки | DONE | `db-v2/stage-05-physical-implementation` → `origin` (remediation docs) | research git log |
| Независимая re-audition | PENDING (внешний шаг) | Результат не объявляется self-GO; передаётся независимому аудиту | `GO-NO-GO.md` |
| Production parity/PITR/RPO/RTO | BLOCKED | Не проверялось; production NO-GO | `remaining-limitations.md` |
| T45/реальное соглашение/taxonomy-22 history | BLOCKED/OPEN | Внешние данные/решения; synthetic joint помечен | `remaining-limitations.md` |

## Проверенные команды (локальный одноразовый PostgreSQL 16.12)

- Baseline product 25: `python -m pytest backend/db_v2/tests -q` на `8d1da8f…` → 25 passed (126.91 s).
- Baseline audit 17: `python -m pytest <audit-reproduction-tests> -q` на `8d1da8f…` → 17 passed (86.25 s).
- Final fresh clone: `python -m pytest backend/db_v2/tests -q` на `91ea1b6…` → 43 passed (377.85 s).
- Upgrade test: `test_remediation_migration_0005_to_0006_backfill_report_and_legacy_coverage` PASS (12.27 s).
- Performance/benchmark: `test_remediation_f14_publication_scaling_over_10k_entries` PASS; 10479 entries validated.
- Historical audit on remediation: 1 passed / 16 failed (90.78 s), ожидаемо (см. `raw-results/audit17-on-remediation.md`).
