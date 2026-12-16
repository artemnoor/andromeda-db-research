# Stage 05.1 — результаты испытаний

> Окружение: PostgreSQL 16.12 (`server_version_num = 160012`), Python 3.11.9, SQLAlchemy 2.0.36,
> Alembic 1.14.0, psycopg 3.3.4, pytest 8.3.4. Каждый прогон создаёт одноразовый кластер PostgreSQL
> в `ANDROMEDA_DB2_TMP`; production и приватные дампы не используются.
> Сырые результаты: [`raw-results/m6/pytest.txt`](raw-results/m6/pytest.txt) (полный verbose-прогон),
> [`raw-results/m6/deploy.txt`](raw-results/m6/deploy.txt), [`raw-results/m6/import-release-evidence.json`](raw-results/m6/import-release-evidence.json),
> [`raw-results/m1/pytest.txt`](raw-results/m1/pytest.txt) … [`raw-results/m5/pytest.txt`](raw-results/m5/pytest.txt).

## 1. Итоговый прогон

**25 passed, 0 failed, 0 skipped, 0 errors** за 117.72 s (полный набор `backend/db_v2/tests`).

| Модуль | Тестов | Результат |
| --- | ---: | --- |
| `test_m1_foundation.py` | 3 | PASS |
| `test_m1_provenance.py` | 1 | PASS |
| `test_m2_org_core.py` | 3 | PASS |
| `test_m3_academic.py` | 3 | PASS |
| `test_m4_identity_provenance.py` | 3 | PASS |
| `test_m5_import.py` | 2 | PASS |
| `test_m5_release.py` | 2 | PASS |
| `test_m6_deployment.py` | 1 | PASS |
| `test_m6_provenance_publication.py` | 4 | PASS |
| `test_m6_recovery.py` | 1 | PASS |
| `test_m6_security.py` | 2 | PASS |

## 2. Матрица M6 A–G

| Буква | Область | Тесты/проверки | Статус |
| --- | --- | --- | --- |
| A | Развёртывание с нуля, повтор, guard | `test_m6_deployment.py::test_clean_deploy_reproducible_schema_and_repeat_migration` (две чистые БД, повторный Alembic, SHA-256 отпечаток схемы совпадает, владелец/RLS/0 утечек), `test_m1_foundation.py::test_migration_repeat_and_guard` (production/имя БД/не-loopback), `scripts/deploy_isolated.py` (deploy, repeat, guard — `raw-results/m6/deploy.txt`) | PASS |
| B | Целостность домена | `test_m2_org_core.py` (3 теста: типы/отношения/кампусы/циклы/конкурентность), `test_m3_academic.py` (3 теста: таксономии, программы/профили/реализации, unknown, joint, стандарты, отношения), `test_m6_provenance_publication.py::test_temporal_contradiction_invalid_intervals_and_no_universal_fact_store` | PASS |
| C | Идентичность | `test_m4_identity_provenance.py::test_external_identifier_classification_reuse_overlap_unknown`, `...::test_match_merge_unmerge_split_rename_recode_and_concurrency` (включая конкурентный merge, split/unmerge, redirects) | PASS |
| D | Provenance | `test_m1_provenance.py::test_provenance_chain_idempotency_and_rollback`, `test_m4_identity_provenance.py::test_receipt_digest_claims_temporal_and_retro_correction`, `test_m6_provenance_publication.py::test_receipt_scope_mismatch_and_idempotency_conflict` | PASS |
| E | Безопасность | `test_m1_foundation.py::test_access_matrix_revoke_emit_and_security_definer`, `test_m6_security.py::test_access_matrix_full_fail_closed_and_direct_sql` (матрица scope, fail-closed unknown/omitted, not_applicable, expired/future/unknown period, прямой SQL 42501 для 5 ролей, внутренние helper, pooled connection/подмена client claims), `test_m6_security.py::test_interorganization_isolation_revocation_historical_and_joint_program` (изоляция организаций, отзыв grant + stale epoch, историческое чтение, совместная программа/соглашение, доступ к обеим сторонам, `authorize_joint`) | PASS |
| F | Публикация | `test_m5_release.py` (v1/v2, controlled changes, historical, race, rollback, retract; incomplete/tamper/immutability), `test_m6_provenance_publication.py::test_publication_reference_closure_failure_detected`, `...::test_publication_corrupted_manifest_corrupted_version_and_policy_mismatch` | PASS |
| G | Импорт и восстановление | `test_m5_import.py` (реальный импорт 410→389, 21 quarantine, taxonomy 16/22, roundtrip, replay, conflict, tampered source), `test_m6_recovery.py::test_pg_dump_restore_preserves_release_verification` (`pg_dump`/`pg_restore`, проверка digest/entries/verify/активации после restore) | PASS |

## 3. Ключевые измеренные результаты

- Реальный импорт: 410 source rows → 389 canonical, 412 observations, 21 quarantined
  (`missing_program_reference`), 390 external identifiers, 226 org relations, 2 taxonomies/38 categories;
  round-trip 1 096 проверок, 0 ошибок.
- Выпуск v1: 1 479 entries, `manifest_digest=98f782942209a68457722121b4aa367ab518fe7b887be1aa32c5340f26c8894e`,
  `verify_release.valid=true` (1 479 проверено).
- Публикационный тест полного цикла: ~40 s (после оптимизации; ранее ~684 s).
- Схема: 79 таблиц + 1 view, 153 функции (93 SECURITY DEFINER), 79/79 RLS enabled, 0 табличных грантов
  прикладным ролям, 0 PUBLIC EXECUTE, владелец всех таблиц `andromeda_db2_owner`.
- Воспроизводимость: две независимо развёрнутые БД имеют одинаковый SHA-256 отпечаток схемы;
  повторный `alembic upgrade head` — no-op, version table содержит только `0005_publication`.

## 4. Что не проверялось в этом прогоне

- Production parity, production backup/RPO/RTO, реальные сетевые/HTTP-клиенты, Directus/Playwright —
  вне Stage 05.1.
- Полная реконструкция commit-time visibility (`recorded_at` vs commit) — ограничение, см.
  `remaining-limitations.md`.
- Историческая миграция taxonomy-22 (14 915/4 240 needs_review) и реальное совместное соглашение —
  не синтезировались и не проверялись как боевые данные.
