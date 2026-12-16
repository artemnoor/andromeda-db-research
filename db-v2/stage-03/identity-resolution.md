# Идентичность и разрешение неоднозначностей

> Компоненты: `idn.external_identifier` (ORG-008), `idn.identity_match` (IDN-001), `idn.identity_change` (IDN-002), `core.entity_designation` (ORG-007), `core.org_relation`, `cur.discipline`, `prg.program/direction`; контракт `contracts/identity-resolution.json`; инварианты `INV-ORG-002`, `INV-PRG-001/005`, `INV-CUR-004`, `INV-IDN-001/002/003`, `INV-TMP-001/002`; гипотезы H01.1 (CONDITIONAL), H01.2 (REJECT), H01.3 (CONDITIONAL), H13.1 (IMPLEMENT).

## 1. Уровни идентичности

| Уровень | Логическая структура | Ключ/область | Не является идентификатором |
|---|---|---|---|
| Внутренний ID | `id` opaque во всех канонических компонентах | PK, никогда не выводится из имени/кода/URL | название, код, URL, номер документа |
| Внешний идентификатор | `idn.external_identifier` (`ORG-008`) | scoped: `scheme + issuer + entity_type + value + valid_period + organization_scope` | глобально уникальный код; ИНН/ОГРН как безусловный ID |
| Официальный код | атрибут/утверждение/внешний ID в области организации/уровня/версии | уникальность только в области; может повторяться/меняться | ID программы/направления |
| Наименование | `core.entity_designation` (`ORG-007`) с `valid_period`, языком, типом | история/периоды; не ключ тождества | имя как ID |
| ID наблюдения/версии | `id` записей наблюдения/версии/выпуска | не ID объекта | версия = объект; выпуск = публикация |
| ID соответствия | `idn.identity_match` | кандидат/подтверждение, не заменяет ID объекта | подтверждённое тождество по сходству |
| Изменение идентичности | `idn.identity_change` | событие/решение; линейность/алиасы выводятся из применённых изменений | удаление исходного ID |

**Пространство внешнего идентификатора** (`idn.external_identifier`) обязательно включает издателя, схему, тип объекта, значение, период действия и область организации (если применимо). Повторное использование ID источником создаёт новое наблюдение/кандидата и никогда не переиспользует внутренний ID.

## 2. Протокол разрешения (8 шагов)

1. **Получение наблюдения:** `prv.observation` с издателем/схемой/типом/значением/периодом/артефактом/локатором; сырьё сохраняется; недостающие поля → explicit unknown/review.
2. **Точный поиск подтверждённых соответствий:** только по подтверждённому `idn.identity_match(status=confirmed)` или внутреннему ID; совпадение кода/имени без области не считается точным подтверждением.
3. **Формирование кандидатов:** `idn.identity_match(status=proposed)` с `method` (exact_code/exact_name/composite/manual/model/other), `confidence`, `evidence_refs`; `proposed` **не меняет** канонический объект.
4. **Проверка доказательств:** `evidence_link` (supports/contradicts/mentions), доступность/сила; конфликт → `prv.contradiction`/`prv.resolution_task`; evidence alone не подтверждает.
5. **Обнаружение неоднозначности:** равенство границы/несколько равновероятных кандидатов → показать всю группу, не выбирать по ранжированию (H01.2: 71,4% при пороге 95% — ранжирование не доказательство).
6. **Редакционное решение:** `gov.editorial_decision` (актор/время/основание/до-после) или утверждённая детерминированная политика; подтверждение требует `evidence_refs ≥1` и `decision_ref`; иначе `proposed`.
7. **Создание/обновление канонического объекта:** отдельный внутренний ID; внешние идентификаторы/названия/отношения привязываются с периодом и источником; никакого auto-merge по имени/коду/семантической близости.
8. **Сохранение основания:** match/decision/evidence/lineage/период; изменения истории не удаляются.

## 3. Операции изменения идентичности

Все операции — `idn.identity_change` с `change_kind`, `source_refs`, `target_refs`, `effective_at`, `decision_ref`, `before/after` snapshot, `status proposed/applied/reverted`; выполняются транзакционно; повторный `change_id`/idempotency key отклоняется; циклы запрещены.

| Операция | Семантика | Защита/обратимость |
|---|---|---|
| `merge` | ≥2 источников → 1 целевой; поглощённые получают `merged_into`, не удаляются | snapshot before/after; связи сохраняются; self/duplicate/type/already merged/цикл отклоняются; self-merge и цикл проверяются триггером/guard в транзакции (PG smoke T04) |
| `split` | 1 источник → ≥2 новых целевых с новыми ID | исходный сохраняется со ссылками/историей; повторный split/merged-объект отклоняется; старые ID не переиспользуются |
| `unmerge` | отмена ошибочного merge | восстанавливает поглощённый snapshot и исторические связи, **не перезаписывает последующие правки target**; unmerge без merge/повторный отклоняется; A↔B цикл не возникает (smoke T04) |
| `rename` | новое `Designation` с периодом; ID сохраняется | старое имя остаётся историческим; ID не меняется |
| `recode` | новый `ExternalIdentifier`/designation с периодом; ID сохраняется | старый код остаётся историческим; scoped uniqueness |
| `transfer` | изменение принадлежности/подразделения через типизированные отношения/период | ID сохраняется; административные циклы запрещены |

**Защита от циклов и потери связей:** (а) внутренний ID — PK, не обновляется; (б) `idn.external_identifier`/`entity_designation` — версии с периодом, а не перезапись; (в) merge lineage проверяется на достижимость target→source в той же транзакции (PG prototype: `trg_identity_no_cycle`); (г) `unmerge` не удаляет target и новые связи; (д) связи/снимки before/after сохраняются в `idn.identity_change`/истории; (е) при отказе операции ничего не меняется.

**Повторное использование внешнего ID:** наблюдение с тем же `(scheme,issuer,type,value)` в новом периоде/области создаёт новую запись/кандидата; если значение уже связано с другим объектом — `conflict`/review, не перепривязка молча.

## 4. Разрешение конфликтов идентичности

- Два кандидата на один внешний ID → `idn.identity_match` записи `proposed`, конфликт в `prv.contradiction`/`prv.resolution_task`; решение редактора фиксирует выбранное соответствие и отклоняет остальные (`rejected/unmerged`), не удаляя доказательства.
- Конфликт «код совпадает, объекты разные» (ИТМО AI360 и Компьютерные технологии, 01.03.02; МГТУ повторы кодов; УрФУ «Биология» на разных уровнях) → разные внутренние ID, обе записи доступны; см. Stage 02 identity-model и тесты.
- Конфликт названий/переименование → новое designation с периодом; старое имя историческое; поиск по имени возвращает все ID.
- Решение может быть отменено новым решением/`unmerge`; история решений сохраняется.

## 5. Проверки и ограничения

- Stage 02: `candidate_match`, `apply_identity_change`, `dedupe_observations` (334 tests passed; включая merge/unmerge/split/rename/recode/transfer/цикл/повтор).
- Stage 03: guard `validate_identity_match` (proposed vs confirmed evidence+decision), `validate_identity_change` (cycle/already merged/unmerge without merge); PG prototype T01 composite scoped external ID (same value different issuer allowed, duplicate key rejected), T04 reversible merge/unmerge/cycle/self; mutation M07/M08 killed.
- Ограничения: универсальное автоматическое определение идентичности не подтверждено (H01.1/H01.3 — недостаточно данных); T45 (слепая разметка нового вуза) OPEN; реальное совместное соглашение не найдено; распределённая согласованность merge/unmerge и конкурентные действия редакторов — Stage 04/05.


## 6. Stage 03.1 — сериализация изменений и scoped external ID периоды

Критические merge/split/unmerge/rename/recode/transfer сериализуются на область идентичности: advisory xact lock (или канонический порядок блокировок/SERIALIZABLE+retry); проверка циклов/уже объединённых/типов выполняется после взятия блокировки в той же транзакции. Два встречных merge A→B и B→A: ровно один applies, второй отвергается `identity_cycle`/`already_merged`; циклов нет. Unmerge восстанавливает поглощённый снимок, сохраняя последующие правки target; split создаёт новые ID, история сохраняется.

`idn.external_identifier` не использует один UNIQUE по периоду. Scoped natural key `(scheme, issuer, entity_type, value, organization_scope)` + классификация периода: `new_scope`, `idempotent_duplicate` (тот же id/digest или период+content_digest → replay), `disjoint_new`, `reuse_after_period` (непересекающийся период другого entity → новый кандидат/наблюдение, auto-merge запрещён), `overlap_conflict`/`overlap_different_entity_conflict` (пересечение без решения запрещено), `review_required_unknown_period` (unknown-граница не доказывает disjoint/overlap), `editorial_overlap_allowed` (только с `editorial_overlap` decision_ref). Порядок вставки не определяет победителя; конфликтующие/повторно используемые идентификаторы сохраняют историю. Детали: `concurrency-contract.md`, `ADR/ADR-032-identity-concurrency-external-id.md`, `tests/test_identity_concurrency.py`, PG16 T01/T04/T15.
