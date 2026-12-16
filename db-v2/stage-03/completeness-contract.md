# Контракт полноты корпуса и seat-aggregation-v3

> Stage 03.1, Defect C. Нормативный контракт: `contracts/seat-aggregation.json` (версия 1.1.0) и `contracts/fact-acceptance.json`. Компонент: `prv.completeness_proof` (assertion, MOD-PROVENANCE). ADR: `ADR/ADR-028-completeness-proof-seat-v3.md`. Stage 02 `seat-aggregation-v2`, `place_aggregation.py` и AP-01…AP-29 не изменялись и остаются воспроизводимыми как legacy-совместимость.

## 1. Проблема

В Stage 03 `adm.seat_aggregate` мог получить `aggregation_status=exact` на основании локальных флагов `completeness`, `union_completeness`, `coverage_completeness`, без формального доказательства того, что проверенный корпус полон. Флаги результата — производные и не могут сами доказывать собственную полноту. Требуется отдельное типизированное утверждение provenance с проверяемыми полями и политикой инвалидизации, при этом нельзя превращать его в универсальный EAV/JSONB-контейнер и дублировать канонические распределения мест.

## 2. Решение и минимальность

Добавлен один компонент `prv.completeness_proof` — типизированное assertion-утверждение в `MOD-PROVENANCE` (не EAV, не JSONB-контейнер, не новый универсальный факт). Он ссылается на источник/редакцию/корпус/checksum, содержит явные исключения, review, decision, confirmed_at и политику инвалидизации. Канонические данные о местах остаются в `adm.seat_allocation`/`adm.allocation_relation`; агрегат остаётся производным снимком `adm.seat_aggregate`. Причина добавления одной записи, а не флагов в агрегате: доказательство должно существовать независимо от вычисленного результата, иметь собственную историю/инвалидизацию и переиспользоваться несколькими расчётами и выпусками.

## 3. Поля доказательства (все обязательны, кроме явно отмеченных)

| Поле | Тип/смысл | Ограничение |
|---|---|---|
| `proof_status` | `complete/partial/unknown/contradictory/expired/superseded/not_applicable` | только `complete` + fresh + reviewed разрешает `exact` в v3 |
| `scope` | typed object: `campaign_ref`, `target_refs` (непустой список), `as_of` | должен совпасть с контекстом/целями/датой агрегата |
| `source_ref` | источник/издатель корпуса | должен существовать; не является истиной сам по себе |
| `document_edition_ref` | редакция документа/корпуса | неизменяемая ссылка |
| `corpus_ref` | идентификатор проверяемого корпуса/набора | связан с checksum |
| `corpus_checksum` | SHA-256 канонического состава/содержимого корпуса | 64 hex; сверяется с `corpus_checksum` результата |
| `method` | метод проверки полноты (`full_enumeration`, `cross_source_diff`, `official_registry`, …) | зарегистрированный детерминированный метод; LLM-вывод не является доказательством |
| `method_version` | версия метода/скрипта | фиксируется для воспроизводимости |
| `exclusions` | явный список исключений; пустой список означает «явно заявлено, что исключений нет» | поле обязательно; каждая запись содержит `item_ref`, `reason`, `decision_ref`; `accepted=false` запрещён |
| `review_ref` | независимое ревью корпуса | обязателен |
| `reviewed_at` | время ревью (timezone-aware) | `<= confirmed_at` |
| `decision_ref` | решение, утверждающее статус/вывод | обязательно |
| `confirmed_at` | время подтверждения (timezone-aware) | `<=` времени оценки; отсутствие `recorded_at`/`observed_at` не подменяет его |
| `invalidation_policy` | условия инвалидизации (новая редакция/корпус/исключение/решение) | непустая строка |
| `valid_until` | опциональная граница действия | если задана, должна быть `> confirmed_at`; наступление делает proof expired |
| `invalidated_at` | опциональное время инвалидизации | наступившее время делает proof expired |
| `superseded_by_ref` | ссылка на новое доказательство | обязательно для status `superseded`; цепочка ациклична |
| `contradiction_refs` | ссылки на противоречащие доказательства/конфликты | непустой список для `contradictory` |
| `missing_targets` | отсутствующие цели/элементы | непустой список для `partial`; запрещён для `complete` |
| `reason` | причина статуса | обязателен для `unknown`/`not_applicable` |

## 4. Семь статусов

- `complete` — все обязательные поля заполнены, review завершён до подтверждения, исключения явно перечислены и подтверждены решениями, нет missing/contradiction/supersede/invalidation/expiry; только этот статус с соответствием scope/checksum/as_of и свежестью разрешает `exact` в `seat-aggregation-v3`.
- `partial` — корпус покрывает известное подмножество; обязателен непустой `missing_targets`; exact запрещён, результат агрегата может быть `partial_lower_bound`/`indeterminate` с bounds.
- `unknown` — полнота не установлена; обязателен `reason`; exact запрещён.
- `contradictory` — есть противоречащие доказательства/конфликт; обязателен непустой `contradiction_refs`; exact запрещён.
- `expired` — истекло `valid_until`/наступило `invalidated_at`; exact запрещён; запись сохраняется.
- `superseded` — заменено новым доказательством; обязателен `superseded_by_ref`; exact запрещён, старое доказательство не удаляется.
- `not_applicable` — полнота корпуса явно неприменима к цели (например, иной тип вопроса); обязателен `reason`; exact не разрешается.

Инвалидизация не переписывает подтверждённое доказательство: создаётся новая запись/статус/ссылка `superseded_by_ref`, история сохраняется; запрещено DELETE.

## 5. Связь с агрегатором

- **`seat-aggregation-v3` (нормативный Stage 03.1):** результат `exact` обязан иметь `rule_version='seat-aggregation-v3'`, `completeness_proof_ref`, `completeness_proof_digest` (канонический SHA-256 доказательства), `corpus_checksum`; `proof_status=complete`; scope (campaign_ref, target_refs, as_of) и checksum совпадают; `confirmed_at <=` времени оценки (`computed_at`/now); нет `invalidated_at <= now`, `valid_until <= now`, `superseded_by_ref`, `contradiction_refs`. Любой другой статус даёт `exact_without_complete_proof`/`exact_without_completeness_proof` и не может быть exact.
- **`seat-aggregation-v2` (legacy-совместимость):** сохранён без изменения семантики и кода Stage 02; результат v2 принимается guard/контрактом для воспроизводимости AP-01…AP-29 и старых снимков, но новые принятия должны использовать v3. `rule_version` обязателен явно; значения вне v2/v3 запрещены.
- **Bounds/partial:** при partial/unknown/contradictory агрегатор возвращает `partial_lower_bound`/`indeterminate`/`conflict`/`unknown`, value отсутствует; completeness proof не подменяет семантику пересечений/покрытия v2.

## 6. 14 формальных кейсов (tests/test_completeness.py)

1. C01 complete proof разрешает v3 exact (scope/checksum/digest совпадают).
2. C02 v3 exact без `completeness_proof_ref` отвергается.
3. C03 `completeness_proof_ref != proof.id` отвергается.
4. C04 отсутствующий объект доказательства отвергается.
5. C05 неверный `completeness_proof_digest` отвергается.
6. C06 несоответствие `corpus_checksum` отвергается.
7. C07 несоответствие campaign scope отвергается.
8. C08 несоответствие target_refs scope отвергается.
9. C09 partial/unknown/contradictory/expired/superseded/not_applicable блокируют exact (6 параметризованных статусов).
10. C10 истёкший `valid_until` блокирует exact.
11. C11 наступивший `invalidated_at` блокирует exact и `allows_exact=false`.
12. C12 все обязательные поля/scope/checksum/exclusions проверяются; пустой exclusions допустим, некорректная запись исключения отвергается.
13. C13 статус-специфичные требования (partial missing_targets, unknown/not_applicable reason, contradictory refs, superseded_by_ref, expired expiry, complete conflict checks).
14. C14 порядок reviewed_at/confirmed_at, future confirmation и valid_until > confirmed_at.
Дополнительно C15 детерминированность digest/scope match, C16 сохранение v2 legacy и обязательность proof для v3.

## 7. SQL-прототип (PG16.12)

`prototypes/pg_smoke_schema.sql`: таблица `proto.completeness_proof` с CHECK по статусам и полям; `seat_aggregate_result` с `rule_version IN (v2,v3)`, `completeness_proof_ref`, digest/checksum; CHECK для v3 exact; триггер `validate_seat_aggregate_v3` проверяет complete/scope/checksum/confirmed_at/invalidation/superseded/contradictory. Smoke T06/T18: complete proof принимается, no-proof/partial/expired/scope mismatch/superseded/contradictory отвергаются, v2 exact legacy принимается, Stage02 AP-01b/AP-26 совпадают.

## 8. Ограничения Stage 04

- Проверка реального объёма/корпуса и независимой полноты BMSTU/ИТМО/УрФУ остаётся Stage 04/05; текущие тесты синтетические/контрактные.
- Физические индексы/хранение/производительность доказательств и агрегатов — Stage 05.
- Источники и метод проверки полноты должны быть утверждены редакционно; автоматическая полнота по наличию файла запрещена.
