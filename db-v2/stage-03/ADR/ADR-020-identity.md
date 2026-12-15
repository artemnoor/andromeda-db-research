# ADR-020 — Идентичность: внутренний ID + scoped внешние ID + кандидаты + обратимые изменения

**Статус:** accepted_stage03_logical. **Связи:** `identity-resolution.md`, `contracts/identity-resolution.json`, H01.1/H01.2/H01.3/H13.1, P-06/P-07/P-19, REQ-IDN-01/02/03, REQ-ORG-02, INV-IDN-001/002/003.

## Контекст
Одинаковые коды/названия — нормальное свойство домена (ИТМО AI360/Компьютерные технологии 01.03.02; МГТУ повторы; УрФУ «Биология» на разных уровнях). Внешние ID переиспользуются источниками, издатели разные. Сходство/ранжирование не доказывают тождество (H01.2 опровергнут: 71,4% при пороге 95%). Нужны merge/split/unmerge без потери связей/истории.

## Альтернативы
1. Естественный ключ (код/название) — ломается на дублях/переименованиях; отклонено (P-06/P-18).
2. Внешний ID как главный ключ — не глобально уникален/переиспользуется; отклонено.
3. **Внутренний opaque ID + scoped внешние идентификаторы + кандидаты/подтверждение (evidence+decision) + обратимые изменения идентичности** — сохраняет историю, поддерживает неопределённость/ручное разрешение; высокая корректность ценой ручных задач; принято.

## Решение
`idn.external_identifier` scoped (scheme, issuer, entity_type, value, valid_period, org scope). `idn.identity_match` proposed/confirmed/rejected/unmerged; confirmed требует evidence_refs≥1 + decision_ref; имя/код/семантическая близость — только method кандидата, auto-merge запрещён. `idn.identity_change` merge/split/unmerge/rename/recode/transfer с decision_ref/effective_at/before-after snapshots; поглощённые ID не удаляются, unmerge восстанавливает снимок/связи и не перезаписывает последующие правки target; циклы/self/повтор/тип проверяются транзакционно; линейность/алиасы выводятся из применённых изменений. Переименование/перекодирование — новые designation/external identifier с периодом; ID сохраняется.

## Последствия
- (+) Нет ложных слияний; история/связи сохраняются; внешние ID корректно scoped; обратимость.
- (−) Ручные кандидаты/очередь; универсальная автоматическая идентификация не подтверждена (H01.1/H01.3 open); T45 open; конкурентность merge — Stage 04.
- Проверки: Stage02 identity tests; Stage03 guard identity; PG T01 composite scope + T04 merge/unmerge/cycle/self; mutation M07/M08; validator token/identity components.
