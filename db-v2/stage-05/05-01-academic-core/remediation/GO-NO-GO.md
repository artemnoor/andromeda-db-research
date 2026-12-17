# GO / NO-GO — Stage 05.1.1 remediation

## Решение

**NO self-GO. Результат передан на независимую повторную проверку (re-audition).**

Предыдущая самооценка Stage 05.1 (`CONDITIONAL GO` для изолированного контура) была
опровергнута независимым аудитом (`8b179039ef55f6ce20a91ba5f6bb8393d03c1093`, 19
подтверждённых дефектов). Настоящий remediation устраняет выявленные дефекты и обновляет
доказательства, но **не объявляет финальный GO**; принятие решения остаётся за независимым
аудитором.

## Что готово к re-audition

- Product: ветка `db-v2/physical-implementation`, коммит
  `91ea1b6bb0a4df5ab4060fc0755f631302c85037` (опубликован в `origin`, без merge в `main`).
- Research: ветка `db-v2/stage-05-physical-implementation`, пакет
  `db-v2/stage-05/05-01-academic-core/remediation/`.
- Миграция `0006_remediation` (forward-only, `0001…0005` неизменны): provenance
  organization scope + backfill report, coverage contract, новые индексы, обновлённые
  функции/права; upgrade 0005→0006 с данными PASS.
- 43/43 product тестов PASS на свежем клоне `91ea1b6…` (PostgreSQL 16.12, 377.85 s),
  0 failed, 0 skipped; 19/19 F-находок покрыты регрессиями.
- Реальный импорт МГТУ: 1459 claims / 1459 evidence links / 1459 accepted receipts,
  0 NULL organization_id, round-trip 1096/0; два чистых импорта дают одинаковый
  `manifest_digest = 64649932adf3960ca9fce137d9bdbef3fff1417da90767047a9f7674cc243fb0`.
- Benchmark >10k entries: 10479-entry full release проходит validate; validate
  `3.32 → 5.05 → 13.08 s` для 1479 → 3479 → 10479 (линейный/предсказуемый рост).
- Исторический audit suite на remediation: 1 passed / 16 failed — ожидаемо
  (старые тесты фиксировали дефекты или не содержали обязательных receipts/грантов);
  см. `raw-results/audit17-on-remediation.md`.

## Что НЕ заявляется

| Пункт | Статус |
| --- | --- |
| Финальное принятие Stage 05.1 | **PENDING independent re-audition** (не self-GO) |
| Production readiness, parity, PITR/RPO/RTO | **NO-GO / BLOCKED-01** (production не опрашивался; локальный pg_dump/restore — не production PITR) |
| Real T45/совместное соглашение, taxonomy-22 historical migration, 21 quarantine | **OPEN / BLOCKED-02 / KL-03** (внешние данные; synthetic не выдаётся за реальное) |
| Commit-time visibility (`recorded_at` ≠ commit) | **Известное ограничение KL-01** |
| Owner/DBA bypass, остаточное сетевое окно после emit_gate, login/SSO/TLS/outbox | **Известное ограничение KL-02** |
| Stage 05.2/05.3 (ADM/CUR/CAR) | **Не начинали**; отдельное решение после re-audition |
| Merge в `main` | **Не выполнялся** |

## Критерии успешной независимой re-audition

1. Повторная проверка product `91ea1b6…` подтверждает отклонение foreign-компонентов,
   полноту `release_required_orgs`, complete/bounded coverage и temporal/duplicate-version
   проверки, ORM/DDL parity contract, свежий LF-клон и воспроизводимость digest, receipts и
   provenance chain реального импорта, конкурентность/отзыв/идемпотентность.
2. Подтверждено, что `0001…0005` не изменены, `main` не затронут, production не опрашивался,
   локальные пути/секреты не опубликованы.
3. Независимый аудитор обновляет/переписывает исторические тесты под remediated-контракт;
   product suite 43/43 и benchmark воспроизведены на чистом клоне.

Только после успешной re-audition возможно отдельное решение по Stage 05.1 (изолированный
контур), а затем — отдельные решения по production и Stage 05.2/05.3.
