# Stage 05.1 — решение GO / CONDITIONAL GO / NO-GO

> **Статус после независимого аудита и remediation 05.1.1:** прежняя самооценка
> `CONDITIONAL GO` ниже признана недействительной как основание для приёмки: аудит
> `8b179039ef55f6ce20a91ba5f6bb8393d03c1093` подтвердил 19 дефектов (F-01…F-19).
> Remediation выполнена в product `91ea1b6bb0a4df5ab4060fc0755f631302c85037` (0006_remediation,
> 43/43 тестов на fresh clone); **финальный GO не объявляется**, результат передан на
> независимую re-audition. Актуальное решение и условия — в
> [`remediation/GO-NO-GO.md`](remediation/GO-NO-GO.md). Production остаётся NO-GO,
> Stage 05.2/05.3 не начинались.

**Решение (историческая самооценка до аудита): CONDITIONAL GO — принять Stage 05.1 в изолированном контуре DB 2.0.
NO-GO для production-развёртывания и для запуска Stage 05.2 без отдельного решения.**

Дата: 2026-12-17. Ветки: research `db-v2/stage-05-physical-implementation` (от `49935b7`),
product `db-v2/physical-implementation` (от `70d780f`).

## 1. Основания для принятия в изолированном контуре

| Критерий | Результат | Доказательство |
| --- | --- | --- |
| M0 входной контроль | PASS | SHA/версии/checksums Stage 02/03/04; `core043.py`/`independent043.py` exit 0; PG 16.12 |
| M1 фундамент | PASS | `0001_foundation`; guard; RLS default deny; 4 tests M1 |
| M2 организационное ядро | PASS | `0002_org_core`; типизированные отношения; временной контроль циклов + конкурентность; 3 tests |
| M3 академическое ядро | PASS | `0003_academic`; таксономии 16/22; программы/профили/реализации; joint; 3 tests |
| M4 идентичность/provenance | PASS | `0004_identity_provenance`; внешние ID, merge/split/unmerge, receipts, temporal; 3 tests |
| M5 реальный импорт и выпуски | PASS | 410→389 canonical, 21 quarantine, 390 external ID, 1479-entry release v1/v2, rollback/retract; 4 tests |
| M6 A–G | PASS | 25 passed / 0 failed / 0 skipped на PostgreSQL 16.12; deploy/reproducibility, security matrix, joint, recovery, corruption detection |
| Воспроизводимость развёртывания | PASS | Две чистые БД дают одинаковый SHA-256 отпечаток схемы; повтор Alembic no-op; `deploy_isolated.py` + guard |
| Backup/restore выпуска | PASS | `pg_dump`/`pg_restore` первого выпуска; `verify_release.valid=true` после restore |
| Документация и свидетельства | PASS | `physical-model.md`, ERD, CSV-матрицы, `import-report.md`, `release-verification.md`, `test-results.md`, `defects-and-fixes.csv`, `remaining-limitations.md`, ADR, raw-results, REPRODUCE |

Все 25 автоматических тестов проходят на PostgreSQL 16.12; production не затрагивался; существующие
backend/frontend/DB 1.0 не изменялись; секреты/приватные дампы не публиковались.

## 2. Условия (что обязательно до production / следующих этапов)

1. **Production readiness — отдельный NO-GO.** Требуются: production parity, реальный backup/PITR и
   проверка RPO/RTO на production-объёме, защита owner/DBA-контура, план миграции/переключения,
   мониторинг/аудит и эксплуатационные регламенты.
2. **Временная семантика.** До битemporal-требований production нужно решить вопрос commit-time visibility
   (`recorded_at` ≠ момент commit) и миграции исторических неполных периодов.
3. **Открытые вопросы Stage 02–04.** T45 (реальное соглашение/документ), S15–S19/S17, taxonomy-22
   historical migration (14 915/4 240 needs_review) остаются открытыми; 21 карантинный offering требует
   решения редактора.
4. **Безопасность.** Прикладной контур работает через `SECURITY DEFINER` + server tokens; до production
   нужны внешний issuance/login flow, защита от owner bypass (инфраструктурно/аудитом), TLS/сетевые
   границы и политика доставки outbox/окна после `emit_gate`.
5. **Stage 05.2/05.3 не начинать** в рамках этого решения: ADM/CUR/CAR не реализованы и отмечены
   `DEFERRED`; требуется отдельное планирование и приёмка.

## 3. Явные NO-GO пункты

- **NO-GO для production-развёртывания** — ограничения из `remaining-limitations.md` (production
  parity, PITR/RPO/RTO, commit visibility, owner bypass, S15–S19/T45, taxonomy-22).
- **NO-GO для использования как замены DB 1.0** — DB 1.0 и существующий backend/frontend не изменялись;
  миграция/переключение не выполнялись.
- **NO-GO для Stage 05.2/05.3** — вне объёма Stage 05.1.

## 4. Итог

Stage 05.1 **принят условно (CONDITIONAL GO)** как воспроизводимая, протестированная и задокументированная
физическая реализация академического ядра DB 2.0 в изолированном контуре. Решение не является
разрешением на production-эксплуатацию.
