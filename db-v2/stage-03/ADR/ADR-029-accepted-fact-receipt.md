# ADR-029 — Квитанция accepted_fact без независимого accepted_value

**Статус:** accepted_stage03.1_logical. **Дата:** 2026-12-16. **Связи:** Defect B; `prv.accepted_fact`; `contracts/fact-acceptance.json` 1.1.0; ADR-014/022; Stage 02 PRV-010.

## Контекст
Stage 02 PRV-010 содержит концептуальный атрибут `accepted_value`, но Stage 03 материализовал его как обязательную независимую колонку квитанции `prv.accepted_fact`. Это дублирует значение канонического владельца и допускает расхождение/устаревание/обход single-owner.

## Альтернативы
1. **Оставить accepted_value в квитанции + триггер синхронизации** — всё равно два хранилища значения, риск расхождения и лишняя запись. Отклонено.
2. **Убрать Stage02 атрибут PRV-010 из модели** — ломает принятую предметную модель Stage02 и покрытие 671 атрибутов. Отклонено.
3. **Квитанция-ссылка:** `canonical_target_ref + canonical_version_ref + predicate + value_digest + value_type + schema_version + canonicalization_version`; `accepted_value` в логической проекции помечается derived/operation input, не хранится; receiver сверяет digest с канонической версией. Принято.

## Решение
- `prv.accepted_fact` не хранит independent `accepted_value`; guard/SQL отклоняют наличие такого ключа/колонки.
- `accepted_value` допустим только как вход операции принятия и производное чтение из `canonical_version_ref`; каноническая сериализация (UTF-8, sorted keys, точные типы, без лишних пробелов) и SHA-256 `value_digest`; receiver/derived read пересчитывает digest.
- Stage02 PRV-010/item semantics сохранены: атрибут остаётся в проекции с пометкой `derived_read_only:not_stored_on_receipt`; canonical owner — единственный владелец значения.

## Последствия
- (+) Устранено дублирование/расхождение; квитанция воспроизводима и проверяема; single canonical ownership.
- (−) Нужно читать canonical_version/поддерживать canonicalization_version; при ретро-исправлении создаётся новая каноническая версия/новая квитанция.
- Проверки: `tests/test_fact_receipt.py` 10 сценариев; M23/M24; PG16 T02 (нет колонки accepted_value, derived view, digest mismatch); validator content check; `provenance-model.md`.
