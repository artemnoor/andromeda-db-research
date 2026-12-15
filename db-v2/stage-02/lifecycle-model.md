# Stage 02 — Жизненные циклы

> 54 жизненных цикла в `domain-model.json.lifecycles`; переходы проверяются `validate_model.py` (states/transitions) и `semantic_engine.py` (текущее состояние). Физические триггеры/статусы — Stage 03.

## 1. Ключевые циклы

| ID | Объект | Состояния | Смысл |
|---|---|---|---|
| LC-ORG | Организация | active → reorganizing/closed; unknown | существование/реорганизация |
| LC-ORG-UNIT | Подразделение | active → reorganized/closed | закрытие/переименование не удаляет |
| LC-PROGRAM | Программа/реализация | active → suspended/closed | закрытие/повторное открытие — новый период, не новый ID |
| LC-RELATION | Отношение | draft → active → terminated | период действия связи |
| LC-CAMPAIGN | Кампания | planned → active → completed/cancelled | этапы приёма |
| LC-OFFERING | Предложение | active → closed/cancelled | предложение кампании |
| LC-POOL | Пул | open → closed/cancelled | конкурс |
| LC-RULE | Правило/версия | draft → published → retired/withdrawn | версия требований |
| LC-ASSERTION | Утверждение/распределение | candidate/draft → accepted/disputed/retracted/superseded | конфликт/принятие |
| LC-FACT | Принятый факт | accepted → retracted/superseded/stale | отзыв/замена |
| LC-DOCUMENT/EDITION | Документ/редакция | draft → active → superseded/cancelled | замена/отмена документа |
| LC-ARTIFACT | Артефакт | captured → stored/omitted/unavailable/not_captured | сохранён/не сохранён |
| LC-OBSERVATION | Наблюдение | ok/partial/failed/not_extracted | качество извлечения |
| LC-CLAIM | Утверждение-кандидат | candidate → accepted/rejected/conflicted/superseded | принятие |
| LC-CONTRADICTION | Противоречие | open → resolved/dismissed/superseded | разрешение |
| LC-PLAN | Учебный план | parsed/unavailable/unverified → archived | план существует даже без документа |
| LC-PLAN-EDITION | Редакция | draft → active → superseded/unavailable | применимость |
| LC-CURRICULUM-ITEM | Экземпляр | unique/ambiguous/unverified | дубликаты |
| LC-DISCIPLINE/CONTENT | Дисциплина/содержание | active → archived/merged/split; content active→superseded | идентичность/версии |
| LC-TAXONOMY | Таксономия/версия | draft → published → archived | версии классификации |
| LC-CLASSIFICATION | Результат | classified/needs_review → approved/rejected | проверка |
| LC-CAREER-TEST/RUN/RESULT | Тест/прохождение/результат | draft/active/archived; started/completed/abandoned; ready/partial/error | версии/прохождения |
| LC-RECOMMENDATION | Рекомендация | active → stale/withdrawn | устаревание |
| LC-SAVED-RESULT | Сохранённый результат | active → revoked/expired/deleted | отзыв/удаление |
| LC-PROMOTION | Продвижение | planned → active → paused/completed | период |
| LC-PROPOSAL/REVISION/REVIEW/DECISION | Редакционный контур | draft→submitted→review→approved/rejected→published; decision effective→reverted | аудит |
| LC-IDENTITY-MATCH/CHANGE | Идентичность | proposed→confirmed/rejected→unmerged; proposed→applied→reverted | merge/split/unmerge |
| LC-RELEASE/ACTIVATION/PUBLICATION | Выпуск/активация/публикация | draft→validated→active→archived/retracted; published→retracted | неизменяемость/отзыв |
| LC-EXTENSION | Расширение | proposed→approved/rejected→archived | управляемое расширение |

## 2. Правила

- Переходы не удаляют предыдущее состояние; история/аудит сохраняются.
- `closed/archived/retracted` не означают физическое удаление; данные остаются доступными для истории/аудита.
- Активированный выпуск (`PUB-001`) неизменяем; смена active — новое событие `PUB-002`.
- `needs_review` не переходит в `approved` без решения; `approved` может быть `rejected` новым решением с сохранением истории.
- `revoked/expired/deleted` сохранённого результата не стирает аудит; payload минимизируется.
- `unavailable` плана/артефакта не делает объект несуществующим.
- `unknown` — состояние, а не «активно по умолчанию».

## 3. Проверки

- Модель: `test_lifecycle_unknown_transition_state`, проверка состояний/переходов в `validate_model.py`.
- Экземпляры: `INVALID_LIFECYCLE_STATE`, `test_static_negative_cases`; отдельные переходы тестируются в career/publication/provenance.

## 4. Ограничения

Концептуальные жизненные циклы не определяют физические enum/CHECK/триггеры; окончательная реализация и миграция существующих статусов — Stage 03.
