# ADR-001 — Изолированная схема DB 2.0 и guard миграций

- Статус: принято (Stage 05.1)
- Контекст: DB 1.0 и production-контур нельзя затрагивать; миграции должны быть воспроизводимы и
  защищены от случайного запуска не в том окружении.
- Решение: отдельный Alembic-контур `backend/db_v2` с пятью forward-only ревизиями
  (`0001_foundation` … `0005_publication`), version table `db2_meta.alembic_version_db2`. Guard в
  `config.py`/`env.py` требует: environment `{test, ci}`, точное имя БД `andromeda_db2_(test|ci)_...`,
  loopback host, PostgreSQL `server_version_num=160012`, маркер `db2_meta.environment`, роль
  `andromeda_db2_migrator` с возможностью `SET ROLE andromeda_db2_owner`. `downgrade()` запрещён.
- Последствия: невозможно случайно мигрировать production-БД; откат — restore/новая миграция.
  Проверено `test_m1_foundation.py::test_migration_repeat_and_guard`,
  `test_m6_deployment.py::test_clean_deploy_reproducible_schema_and_repeat_migration`,
  `scripts/deploy_isolated.py`.
