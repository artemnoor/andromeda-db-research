# ADR-031 — Fail-closed доступ, проверка периода grant и epoch emit-gate отзыва

**Статус:** accepted_stage03.1_logical. **Дата:** 2026-12-16. **Связи:** Defect E/F; `gov.permission_grant`; `contracts/access-revocation.json` 1.1.0; `access-control.md`; `concurrency-contract.md`; ADR-023.

## Контекст
Stage 03 guard доступа возвращал allow при отсутствующих/unknown scope-измерениях, не проверял valid_period grant, принимал отсутствие server identity; отзыв был только флагом строки. In-flight вычисление в repeatable read snapshot могло выдать ответ/чанк/экспорт после commit отзыва. Нужны fail-closed доступ и явная координация revoke/emit с документированным остаточным сетевым окном.

## Альтернативы
1. **Полагаться только на RLS при чтении строк** — не покрывает кеш/поиск/экспорт/чанки и in-flight вычисления; повторный запрос после отзыва может не выполняться. Отклонено как единственная мера.
2. **Глобальная блокировка всех запросов на время отзыва/выдачи** — простая, но сериализует несвязанные области и ухудшает доступность; противоречит области grant. Отклонено.
3. **Fail-closed типизированный scope + valid_period + server identity + epoch lock/emit-gate на область grant** — revoke берёт exclusive advisory xact lock, bump epoch/authorization_version; emit-gate в свежей READ COMMITTED транзакции берёт shared lock, проверяет fresh grant/epoch/period; RR snapshot запрещён; residual window документируется. Принято.

## Решение
- Scope-измерения различают explicit/unrestricted/not_applicable/unknown/omitted; unknown/omitted всегда deny; unrestricted покрывает только explicit; not_applicable только not_applicable.
- `valid_period` обязателен, half-open, проверяется против server authoritative time; future/expired/unknown deny.
- Identity только server_session (actor_ref/roles/authorization_version), client-claimed не принимается.
- Revoke/emit protocol: exclusive `pg_advisory_xact_lock('grant:<id>')` vs shared `pg_advisory_xact_lock_shared`; emit gate в свежей транзакции, повторять на каждом чанке/экспорте; revoke ждёт активные emit, после commit новые невозможны. Residual network window после финального gate commit/send явно документируется и ограничивается чанками.

## Последствия
- (+) Fail-closed, проверяемый период/идентичность/область; in-flight repeatable-read теряет право выдачи; конкурентные revoke/emit сериализуются по области.
- (−) Нужны server-side session resolution, advisory lock/epoch infrastructure, per-chunk gate; уже доставленные байты нельзя отозвать (residual window честно указан). Физические роли/RLS/нагрузка — Stage 04/05.
- Проверки: `tests/test_access_revocation.py` 14 сценариев + concurrency; M30–M33; PG16 T08/T17; `access-control.md`.
