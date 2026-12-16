# ADR-030 — Разделение содержания выпуска, валидации и активации

**Статус:** accepted_stage03.1_logical. **Дата:** 2026-12-16. **Связи:** Defect D1–D4; `pub.release`/`pub.release_manifest_entry`/`pub.release_validation`/`pub.release_activation`; `contracts/publication.json` 1.1.0; `concurrency-contract.md`; ADR-019.

## Контекст
В Stage 03 `pub.release.status` смешивал immutable содержание, факт проверки и состояние активной публикации. Trigger манифеста проверял только одну сторону UPDATE (COALESCE), release можно было мутировать/удалить, активация проверяла лишь наличие записей манифеста и не была привязана к конкретной passed-валидации и digest; конкурентные активации не сериализовались.

## Альтернативы
1. **Оставить одну таблицу release с флагами** — сохраняет обходы и гонки, failed-валидации не хранятся. Отклонено.
2. **Только триггерные запреты без отдельной записи валидации** — невозможно доказать, что активирован именно проверенный digest и сохранить failed/revoked историю. Отклонено.
3. **Разделить immutable content + append-only validation + activation state** — `pub.release` (FSM draft→validated→archived/retracted, active derived), `pub.release_validation` (bound to manifest_digest, passed/failed/revoked), `pub.release_activation` (pinned validation_ref+manifest_digest, active/completed/cancelled), OLD+NEW triggers, required components/reference closure/digest recomputation, advisory xact lock + partial unique + outbox в одной транзакции. Принято.

## Решение
- `pub.release` content неизменяем после draft/validation; DELETE запрещён; status только FSM, `active` не mutable статус.
- `pub.release_manifest_entry`: изменение только в draft; триггер проверяет OLD и NEW status для INSERT/UPDATE/DELETE; перенос между релизами/delete после validation запрещён; digest детерминирован по отсортированным записям; ссылки замкнуты в манифесте.
- `pub.release_validation`: append-only; passed требует пустых errors, полного обязательного состава, closure, совпадения digest; failed/revoked сохраняются; активация использует последнюю passed для точного digest.
- `pub.release_activation`: сериализация exclusive advisory xact lock на channel+scope, один active, previous→completed, outbox в той же транзакции; rollback — новая активация.

## Последствия
- (+) Устранены D1–D4 обходы/гонки; проверяемая история проверок и активаций; читатели видят целостный выпуск.
- (−) +1 компонент `pub.release_validation` (101 всего) и больше строк/проверок; физические индексы/нагрузка — Stage 04/05.
- Проверки: `tests/test_publication_lifecycle.py`; M28/M29; PG16 T05/T14/T17; `publication-protocol.md`; `concurrency-contract.md`.
