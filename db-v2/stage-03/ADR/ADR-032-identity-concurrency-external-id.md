# ADR-032 — Сериализация изменений идентичности и классификация пересечений внешних ID

**Статус:** accepted_stage03.1_logical. **Дата:** 2026-12-16. **Связи:** `idn.external_identifier`, `idn.identity_change`; `contracts/identity-resolution.json` 1.1.0; `identity-resolution.md`; `concurrency-contract.md`; ADR-020.

## Контекст
Trigger проверки цикла merge читал lineage вне сериализации: два встречных merge A→B и B→A могли пройти check-then-act гонку. Внешний scoped ID имел UNIQUE по началу периода, что либо отвергало допустимые непересекающиеся периоды/повторное использование, либо не различало конфликт пересечения, unknown-период и редакционное решение.

## Альтернативы
1. **Один UNIQUE(scoped key, period_start)** — неверно моделирует half-open/open/unknown периоды, пересечения и повторное использование после периода; не различает conflict/reuse/editorial decision. Отклонено.
2. **Автоматическое разрешение пересечений по порядку вставки/времени** — скрывает конфликт, нарушает детерминизм. Отклонено.
3. **Сериализация критических изменений идентичности + явная классификация пересечений** — advisory xact lock/канонический порядок блокировок/SERIALIZABLE+retry с проверкой цикла после lock; классификация периодов new_scope/idempotent_duplicate/disjoint_new/reuse_after_period/overlap_conflict/review_required_unknown_period/editorial_overlap_allowed; disjoint reuse создаёт кандидат/наблюдение без auto-merge; overlap требует решения. Принято.

## Решение
- Merge/split/unmerge/rename/recode/transfer сериализуются на область идентичности; проверка циклов после взятия lock в той же транзакции; история снимков сохраняется.
- Scoped external ID: natural key `(scheme, issuer, entity_type, value, organization_scope)` + period relation; exact duplicate replay; неизвестная граница → review; пересечение без `editorial_overlap` decision_ref → конфликт; непересекающийся reuse другим entity → `reuse_after_period` без auto-merge.
- Порядок вставки не определяет победителя; конфликтующие записи сохраняются/отклоняются согласно решению.

## Последствия
- (+) Нет циклов/гонок; корректная семантика периодов/повторного использования; каждое пересечение имеет явный статус/решение.
- (−) Нужны транзакционные блокировки/retry и редакционный процесс для пересечений; производительность под нагрузкой — Stage 04/05.
- Проверки: `tests/test_identity_concurrency.py`; M35; PG16 T01/T04/T15; `identity-resolution.md`.
