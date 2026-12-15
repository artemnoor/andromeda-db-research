# ADR-019 — Публикация: локальные ревизии + глобальный манифест + атомарная активация + outbox

**Статус:** accepted_stage03_logical. **Связи:** `publication-protocol.md`, `contracts/publication.json`, H09.2/H09.3/H11.2/H04.2/H17.1, P-01/P-16/P-21, REQ-PUB-01/02/03, INV-PUB-001/002.

## Контекст
Нужно: неизменяемый опубликованный выпуск; один активный в области/канале; воспроизводимость; локальные изменения университета без копирования всей БД; rollback; события/повтор; предотвращение смешения несовместимых состояний; атомарная смена выпуска.

## Альтернативы
1. Полный глобальный снимок БД — просто, но копирует всё при изменении одного вуза/дорого; H09.3 показал локальные наборы эффективнее; не как обязательный механизм.
2. `release_id` на таблицах без манифеста/активации — P-01 (57/67 без guard), нет полного состава/воспроизводимости; отклонено.
3. **Локальные неизменяемые ревизии/строки + `pub.release` + `pub.release_manifest_entry` (component/row/digest/scope) + `manifest_digest` + `pub.release_activation` (partial unique active) + `pub.publication_event` + transactional outbox** — полный состав, детерминированный digest, атомарная активация, история/rollback; принято.
4. Инкрементальные события без снимков/манифеста — сложный replay; используется как event log/outbox, но не единственный published state.

## Решение
Release создаётся из immutable canonical rows/versions; manifest entries перечисляют состав/digest/scope/версии; validated/active release неизменяем; активация — одна транзакция с проверкой validated+manifest non-empty, advisory/row lock, завершением предыдущей активации, вставкой новой active, событием/outbox; один active на channel+scope; читатели pinned release; rollback — новая активация; повторное событие/команда идемпотентны; сбой откатывает всё. Производные пересобираются/inвалидируются после активации; персональные/аналитические/операционные данные не входят автоматически.

## Последствия
- (+) Воспроизводимость, отсутствие смешения, локальные изменения без копии всего, полный аудит/rollback.
- (−) Manifest/serialization/immutability-контроль; исторические releases без manifest требуют реконструкции; физические триггеры/права — Stage 05; production backup/parity не проверен.
- Проверки: PG T05/T13 (immutable manifest, one active, rollback, outbox once, rollback failure); guard activation; mutation M17; validator publication policies; Stage02 publication tests.
