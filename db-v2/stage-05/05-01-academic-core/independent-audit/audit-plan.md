# Stage 05.1 — план независимого аудита (M0–M4)

> Аудитор: независимая проверка (не автор реализации). Реализация не исправлялась,
> миграции/тесты не ослаблялись, DB 1.0 и production не затрагивались. Все работы — в
> отдельном worktree/локальной копии на одноразовом PostgreSQL 16.12.

## 1. Входные нормативные источники

- `db-v2/AGENTS.md`, `PROJECT_STATE.md`, `DECISIONS.md`, `OPEN_QUESTIONS.md`;
- `db-v2/stage-02/semantic-contract.md`, `domain-model.json`, `business-invariants.csv`,
  `identity-model.md`, `temporal-semantics.md`;
- `db-v2/stage-03/logical-model.json`, `contracts/publication.json`,
  `contracts/access-revocation.json`, `contracts/fact-acceptance.json`,
  `contracts/identity-resolution.json`, `invariant-enforcement.csv`,
  `publication-protocol.md`, `access-control.md`, `identity-resolution.md`;
- `db-v2/stage-04/implementation-roadmap.md`;
- документация Stage 05.1: `PLANS.md`, `physical-model.md`, `remaining-limitations.md`,
  ADR-001…007, `import-report.md`, `release-verification.md`;
- физические миграции `backend/db_v2/andromeda_db2/sql/0001…0005`, SQLAlchemy-модели,
  адаптер `adapters/bmstu.py`, `operations_publication.py`, 25 тестов продукта.

## 2. Блоки и сохранение прогресса

| Блок | Задачи | Артефакты | Статус |
| --- | --- | --- | --- |
| **M0 — воспроизведение** | Клоны и точные SHA; diff к 70d780f; PG 16.12; развёртывание 5 миграций; повтор миграций; guard; фактическая схема/ORM/гранты/RLS; прогон 25 тестов; backup/restore; deploy script | `raw-results/m0/*`, `verify_physical_claims.py` (см. reproduction-tests), `audit-report.md §2` | **ВЫПОЛНЕН** |
| **M1 — безопасность и публикация** | Проверка P0.1/P0.2/P0.3 контрпримерами; реестр всех экспортируемых SECURITY DEFINER; права/области/гранты/identity/joint; accepted_fact; статический обзор QL/RLS/emit_gate | `test_p0_publication.py`, `test_p0_security.py`, `function-access-registry.csv`, `findings.csv` F-01…F-07, F-15…F-18 | **ВЫПОЛНЕН** |
| **M2 — целостность, идентичность, история** | Проверка digest/claims/decision/obs/provenance; temporal valid/known/unknown/open/retro; merge/split/unmerge/redirects; recode/identity scope; конкурентный merge; independent receipt tests | `test_p0_security.py` (receipt), `test_p1_identity_temporal.py`, `findings.csv` F-05…F-09, F-12, F-17 | **ВЫПОЛНЕН** |
| **M3 — конкуренция, модель, импорт, производительность** | Реальные соединения PG: activation race/timestamp, revoke race, validate idempotency, same-key activation/rollback; ORM vs DB constraints; реальный импорт/контрольные строки/hash pinned/fresh import digest; benchmark + scaling + EXPLAIN | `test_p1_concurrency.py`, `test_m3_import_audit.py`, `test_p1_reproducibility.py`, `test_m3_deploy_recovery.py`, `raw-results/m3/*`, `findings.csv` F-08, F-10…F-14, F-19 | **ВЫПОЛНЕН** |
| **M4 — приёмка и план** | Матрица 21 условия, свод findings, NO-GO, remediation-plan, README/REPRODUCE, публикация ветки аудита | `acceptance-matrix.csv`, `audit-report.md`, `remediation-plan.md`, `GO-NO-GO.md`, `REPRODUCE.md`, ветка `db-v2/stage-05-01-independent-audit` | **ВЫПОЛНЕН** |

## 3. Методы и границы

1. **Не доверять самооценке**: все количественные заявления проверены запросами к фактической БД
   и независимым запуском тестов; ранее опубликованные raw-results не использовались как доказательство.
2. **Изолированность**: собственный кластер PostgreSQL 16.12, отдельные БД на каждый сценарий;
   только синтетические/разрешённые публичные данные МГТУ.
3. **Контрпримеры**: для каждого P0/P1 — минимальный сценарий через прикладные роли и
   проверка фактического состояния таблиц; статические дефекты помечены `STATIC_RISK`.
4. **Не исправлять реализацию**: никаких изменений в product-ветке/миграциях/тестах;
   аудит-тесты и отчёт только в research-ветке `db-v2/stage-05-01-independent-audit`.
5. **Не начинать Stage 05.2** и не выполнять merge в main.
6. **Ограничения**: production parity/PITR/RPO/RTO, реальное совместное соглашение (T45),
   taxonomy-22 historical migration и внешний сетевой/IdP-контур не проверялись
   (BLOCKED/KNOWN_LIMITATION); commit-time visibility — ранее принятое ограничение.

## 4. Критерий завершения аудита

- Все 25 существующих тестов воспроизведены независимо;
- заявленные физические характеристики и импорт проверены независимо;
- P0.1/P0.2/P0.3 имеют подтверждение или опровержение с доказательством;
- проверены все 78 экспортируемых SECURITY DEFINER функций и ключевые внутренние;
- сформированы 21-строчная матрица приёмки, findings.csv с категориями,
  remediation-plan и GO/NO-GO;
- артефакты и тесты опубликованы в отдельной ветке исследования без изменения product-ветки.
