# Ревью сложности и минимальной достаточности (Stage 03.1)

> Объект: `db-v2/stage-03/` после устранения дефектов A–F. Машинная истина — `logical-model.json`; отчёт сборки — `raw-results/build-summary.json`.

## Итоговые метрики

- **16 модулей**, **101 логический компонент**, **207 логических отношений** (190 отношений Stage 02 + 17 механизмов, включая новые LREL-X16/X17/X18), **96/96** концептуальных понятий, **671/671** предметных атрибутов Stage 02, **1202 строки** `logical-attributes.csv` (671 предметный + механизменные/технические атрибуты), **50 инвариантов**, **66 требований**, **48 гипотез**, **87 сценариев**.
- Классы компонентов: 45 canonical, 14 assertion, 4 relationship, 7 dictionary, 11 event, 2 observation, 5 optional, 9 derived, 3 operational, 1 deferred. Распределение проверяется валидатором/сборкой; 101 ≠ 101 физическая таблица — это логические контракты, часть станет представлениями/вложенными значениями/ typed collections.

## Что добавлено в Stage 03.1 и почему это минимально

| Компонент | Класс | Зачем | Почему нельзя без отдельной записи/почему не EAV |
|---|---|---|---|
| `prv.completeness_proof` | assertion | Формальное доказательство полноты корпуса для `seat-aggregation-v3` (Defect C): независимое от агрегата утверждение с scope/source/edition/corpus/checksum/method/exclusions/review/decision/confirmed_at/invalidation и 7 статусами | Флаги внутри `adm.seat_aggregate` не доказывают собственную полноту, не имеют независимой истории/ревью/инвалидизации и могли бы быть самозаявлены. Переиспользование `prv.claim` без типизированной схемы размывало бы обязательные поля/статусы; универсальный JSONB/EAV запрещён. Одна типизированная запись покрывает все агрегаты и версии корпуса |
| `pub.release_validation` | event | Отдельная append-only запись проверки выпуска, привязанная к точному `manifest_digest` (Defect D) | Смешение immutable содержания, результата проверки и активации в одной строке `pub.release` создавало обходы/гонки. Хранение результата в mutable поле релиза не сохраняет failed/revoked историю и позволяет активировать без passed-валидации. Одна запись на попытку валидации минимальна и не дублирует манифест |

Также добавлены **механизменные logical attributes** (не новые компоненты) для уже существовавших структур (`prv.accepted_fact`, `pub.release`, `pub.release_manifest_entry`, `pub.release_activation`, `pub.publication_event`, `adm.seat_aggregate`, `gov.permission_grant`, `ext.extension_definition`, `ext.typed_extension_value`, `ext.extension_relation`, `idn.external_identifier`), чтобы поля контрактов/SQL не были «скрытыми» в текстовых ограничениях. Это устраняет расхождение модель/контракт/документ без роста числа компонентов.

## Проверка «не разрослось ли»

- По сравнению с Stage 03 (99 компонентов, 204 отношения) рост: +2 компонента (+2.0%), +3 механизменных отношения (+1.5%), +116 строк логических атрибутов (механизменные/технические). Предметная модель Stage 02 (96 concepts/671 attributes/190 relationships/50 invariants/66 requirements) не изменена.
- `prv.accepted_fact` не стал EAV/универсальным фактом: он остаётся квитанцией, теперь без независимого `accepted_value`; это уменьшает дублирование, несмотря на добавление полей ссылки/digest.
- `adm.seat_aggregate` остаётся производным снимком; доказательство полноты — ссылка на `prv.completeness_proof`, а не копия корпуса/распределений.
- `pub.release`/`manifest`/`validation`/`activation` — разделение ответственности, а не дублирование: каждая запись имеет единственного владельца и неизменяемую роль; `active` не хранится как mutable статус релиза.
- `ext.extension_definition`/`typed_extension_value`/`extension_relation` остаются типизированными колонками с проверками owner/applies_to/cardinality/unit/version/archive/core conflict; JSONB/EAV-контейнер не введён.
- 9 derived компонентов не являются источником истины; 1 deferred (EVT-001) не инстанцируется; operational записи не хранят академические факты.

## Согласованность артефактов

- `canonical-ownership-review.csv` — 101 строка, один canonical_owner на компонент, запрет дублирующего хранения (включая запрет independent accepted_value и active-статуса релиза).
- `invariant-test-coverage.csv` — 50/50 инвариантов с ссылками на тесты; 32 `executable_reference` + 18 `conceptual_or_partial` сохранены (D-15 не сломано).
- `contracts/*.json` (13) обновлены до версий 1.1.0 для затронутых механизмов; `logical-model.json`/schema/CSV/Mermaid пересобраны; validator 0 issues; negative tests расширены.
- `independent-review-response.md`, `counterexamples.csv`, `defects-and-fixes.csv` (D-01…D-23), `completeness-contract.md`, `concurrency-contract.md` синхронизированы с моделью и тестами.

## Вывод

Сложность Stage 03.1 обоснована двумя подтверждёнными контрактными пробелами (доказательство полноты и запись валидации выпуска) и устранением дублирования значения в квитанции. Дальнейшее сокращение потребовало бы вернуть self-asserted полноту/смешанную валидацию или универсальный EAV/JSONB; это отклонено. Рост ограничен и проверяем; минимальная достаточность сохранена, физическая реализация и оптимизация — Stage 04/05.
