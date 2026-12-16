# ADR-033 — Атомарная идемпотентность локальных команд и связанный outbox

**Статус:** accepted_stage03.1_logical. **Дата:** 2026-12-16. **Связи:** `contracts/ingestion.json` 1.1.0; `transaction-model.md`; `concurrency-contract.md`; `ing.ingestion_run`/`ing.idempotency_record`.

## Контекст
`idempotency_apply` делал `SELECT … FOR UPDATE`, затем `INSERT` при отсутствии строки: при гонке двух первых запросов возможны unique violation/дублирование эффекта или неверное поведение; незавершённая запись возвращалась как replay с `None`. `process_outbox_once` помечал событие обработанным без выполнения бизнес-эффекта. Требуется простая атомарная модель для локальных команд и state machine для длительных/внешних операций.

## Альтернативы
1. **SELECT FOR UPDATE + INSERT** — check-then-act гонка на отсутствующей строке, ложные конфликты/дубли эффектов. Отклонено.
2. **Распределённый exactly-once/2PC с внешними системами** — вне области Stage 03, недоказуемо без протокола внешней стороны. Отклонено.
3. **Локально: effect + result + idempotency row в одной транзакции через insert-on-conflict unique; внешние/длительные: state machine; outbox: effect + processed_event в одной транзакции.** Принято.

## Решение
- Локальная команда: `INSERT INTO idempotency_record(... status=completed ...) ON CONFLICT (scope,key) DO NOTHING RETURNING`; если вставка прошла — эффект в той же транзакции; если конфликт — соперник закоммитил (replay при том же digest, conflict при другом), либо откатился (тогда insert проходит). Rollback удаляет эффект и резервирование. Уникальный ключ сериализует гонку.
- Длительная/внешняя операция: `received → in_progress → completed | failed_retryable | failed_terminal | conflict`; `failed_retryable → in_progress | failed_terminal`; payload digest неизменяем; запрещённые переходы отвергаются.
- Outbox: `apply_outbox_event` в одной транзакции пишет `outbox_effect` и `processed_event(event_id,effect_ref)`; FK/проверка запрещают processed без effect; повторная доставка — duplicate без нового эффекта; ошибка эффекта откатывает оба.

## Последствия
- (+) Нет гонки первого ключа, нет маркера без эффекта; безопасный retry/rollback; простая модель для большинства команд.
- (−) Сетевые повторы/доставка во внешние системы остаются at-least-once с идемпотентным обработчиком; retention/cleanup idempotency записей — Stage 05.
- Проверки: `tests/test_idempotency_outbox.py` 11 сценариев; M12/M34; PG16 T12/T13/T16 (конкурентный same key, rollback, outbox failure).
