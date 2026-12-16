# ADR-028 — Формальное доказательство полноты корпуса и seat-aggregation-v3

**Статус:** accepted_stage03.1_logical. **Дата:** 2026-12-16. **Связи:** Defect C; `prv.completeness_proof`; `adm.seat_aggregate`; `completeness-contract.md`; `contracts/seat-aggregation.json` 1.1.0; `prototypes/pg_smoke_schema.sql`; Stage 02 `seat-aggregation-v2` / `place_aggregation.py`.

## Контекст
Stage 03 допускал `exact` в `adm.seat_aggregate` на основании локальных completeness-флагов результата. Это self-asserted полнота без независимого доказательства, scope/checksum/ревью/инвалидизации. Stage 02 эталон `seat-aggregation-v2` и fixture AP-01…AP-29 должны оставаться воспроизводимыми и не переписываются.

## Альтернативы
1. **Оставить флаги в агрегате, ужесточив названия** — не доказывает полноту: результат сам себя подтверждает, история/ревью/инвалидизация отсутствуют. Отклонено.
2. **Переиспользовать `prv.claim` + `prv.accepted_fact` без типизированной схемы** — размывает обязательные поля доказательства, статусы и связь с корпусом; легко превращается в EAV. Отклонено.
3. **Универсальный JSONB-контейнер доказательств** — теряет типизацию/CHECK/аудит. Отклонено (H12.1).
4. **Минимальный типизированный компонент `prv.completeness_proof` + `seat-aggregation-v3`** — отдельное assertion provenance с обязательными полями/7 статусами; v3 exact требует fresh complete proof; v2 сохранён как legacy. Принято.

## Решение
- Новый компонент `prv.completeness_proof` (класс assertion, MOD-PROVENANCE) с полями scope/source/edition/corpus/checksum/method/version/exclusions/review/decision/confirmed_at/invalidation, статусами `complete/partial/unknown/contradictory/expired/superseded/not_applicable`.
- `seat-aggregation-v3` — нормативная семантика Stage 03.1: exact только при complete/fresh/reviewed proof, совпадении scope/corpus_checksum/completeness_proof_digest и отсутствии инвалидизации/expiry/supersede/contradiction.
- `seat-aggregation-v2` и `place_aggregation.py`/AP-01…AP-29 не изменяются; v2 принимается как legacy read-only для воспроизводимости.
- Инвалидизация — новая запись/ссылка/статус, не переписывание подтверждённого доказательства; DELETE запрещён.

## Последствия
- (+) Formal completeness, проверяемая независимо от агрегата; traceability к корпусу и решению; v2 regression сохранён.
- (−) +1 компонент (101 всего) и +3 механизменных атрибута агрегата; нужны редакционные доказательства полноты реальных корпусов (Stage 04/05).
- Проверки: `tests/test_completeness.py` 16+ тестов/14 кейсов; M25–M27 killed; PG16 T06/T18; validator consistency; `completeness-contract.md`.
