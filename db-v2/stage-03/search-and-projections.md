# Поиск и производные представления

> Компоненты: `search.search_document`, `search.embedding`, `adm.seat_aggregate`, `adm.requirement_evaluation`, `cur.individual_trajectory`, `car.test_result`, `car.recommendation`, `gov.analytics_metric`, `prv.resolution_task`; контракты `contracts/semantic-search.json`, `projection-rebuild.json`, `access-revocation.json`; инварианты `INV-UNC-002`, `INV-GOV-002`, `INV-CAR-001`, `INV-REF-001`; гипотезы H16.1 (REJECT), H16.2 (CONDITIONAL), H16.3 (REJECT), H17.1/H17.2/H17.3 (REJECT), H09.1 (IMPLEMENT/CONDITIONAL), H20.2 (CONDITIONAL), H10.2 (IMPLEMENT), H16.x; Stage11/Stage10 данные.

## 1. Разделение видов поиска и идентификации

- **Точный поиск по внутреннему ID** — PK/opaque ID; единственный безусловный идентификатор.
- **Поиск по внешнему коду** — scoped (издатель/схема/тип/организация/период); возвращает все совпадения/ID, не сливает.
- **Поиск по названию/designation** — строки/нормализация/морфология; несколько объектов с одинаковым названием возвращаются раздельно.
- **Полнотекстовый/структурный поиск** — фильтры по release/campaign/org/level/study_form/funding и т.п., проверенные в контексте; лексический вариант не является обязательным ядром (H16.1 отклонён).
- **Семантический поиск** — E5-векторы по подготовленным `search_document`; только производный слой; близость не доказывает идентичность/истину.
- **Поиск по отношениям** — реляционные JOIN/рекурсивные CTE с проверкой доступа на каждом шаге (H20.1); отдельная графовая БД не вводится; предрасчитанные пути — только выборочно (H20.2 CONDITIONAL, +36% WAL).

**Идентификация ≠ поиск:** `idn.identity_match` требует evidence+decision; результаты поиска никогда не вызывают auto-merge/каноническое изменение.

## 2. Производный поисковый документ и вектор

`search.search_document`:
- `id`, `source_component`, `source_row_version_ref` (immutable row/version), `content_kind`, `text`, `text_version`, `content_digest`, `data_release_ref`, `access_scope` (organization/classification/status), `status fresh/stale/deleted/revoked`, `computed_at`, `source_dependencies`.
- Строится только из опубликованных/принятых разрешённых данных (release-bound); не входит в canonical release manifest; пересобираем; содержит ссылку на источник/локатор/доказательство для ответа.

`search.embedding`:
- `id`, `search_document_ref`, `model_version` (E5), `dimensions`, `vector`, `source_text_digest`, `source_data_release_ref`, `status prepared/stale/invalid`, `prepared_at`.
- Вектор привязан к версии текста/модели/данных; при изменении текста/выпуска/модели/прав прежний вектор недействителен (stale/invalid).
- Подготовка векторов выполняется заранее/вне запроса (Stage10/11: E5 с пересчётом в запросе 263.5 мс против 13.18 мс с готовыми векторами; 35 328 Б на 23 фрагмента; модель ~492.8 МБ; p95 30.38 мс при 100 запросах/с на стенде). Вектор **не** хранится как канонический факт.
- Выбор отдельной векторной СУБД без объективного основания не делается: на Stage 03 достаточно производной структуры в PostgreSQL/внешнем индексе после Stage 04; физический выбор — Stage 05.

## 3. Процесс пересчёта, свежесть, удаление, отзыв прав

1. Источник изменился/новый release/модель/права → событие инвалидации (outbox/зависимости) или проверка версии при чтении.
2. Пересчёт/пересборка: чтение immutable source/version → построение документа → embedding → запись новой версии/статуса; идемпотентно по `(projection_id, source_digest_set, algorithm/model_version, access_version)`; старая версия помечается stale/архивируется.
3. Атомарная замена/указатель версии; читатели видят старую или новую проекцию целиком, не смесь; при сбое старая остаётся/отказ, partial не публикуется.
4. **Удаление источника:** документ/вектор помечается deleted/revoked/excluded; поиск не возвращает; tombstone/аудит по retention policy.
5. **Отзыв прав:** `authorization_version++`/revoked; access-фильтр до ранжирования и проверка версии полномочий в ответе; устаревшие проекции/кеши/индекс не выдаются; пересборка выполняется с текущей политикой.
6. **Восстановление:** производные пересобираются из канонических данных/release; они не backup-источник истины.

## 4. Достаточность доказательств и отказ

- Семантический поиск может вернуть кандидатов на вопрос, для которого нет ответа (исследование: E5 вернул кандидатов на 24 из 25 вопросов без ответа). Поэтому:
  - результат ранжирования — кандидаты, не доказанный ответ;
  - для ответа требуется найденное свидетельство/подтверждённый факт (source/evidence/release), проверка контекста (год/кампания/организация/форма), достаточность доказательства;
  - при отсутствии достаточных данных/низкой уверенности/неполном контексте — явный отказ/уточняющий вопрос, **не** ближайший кандидат как достоверный объект;
  - при равенстве/неоднозначности показывать все варианты/группу, не выбирать произвольно;
  - исключённые/закрытые/устаревшие/чужие кампании отсекаются до ранжирования (в исследовании 690 запросов с отсутствующим годом отсечены).
- Порог достаточности — предварительный/настраиваемый; Stage 04 должен определить критерии/метрики на целевом корпусе (H16.2 CONDITIONAL; unknown-поведение открыто `OB-19`).

## 5. Производные вычисления и проекции

| Представление | Канонические источники | Формула/алгоритм | Версия/актуальность | Время/предрасчёт | Инвалидация/восстановление |
|---|---|---|---|---|---|
| Каталог программ/направлений/организаций | core/prg/org_relation/designation/implementation + release | published views/API DTO | release/version; синхронно/на чтении или release-bound | по требованию; кэш только release-bound | новый release/изменение строки; rebuild |
| Сравнение программ | те же + admission/curriculum/tuition | агрегация выбранных published данных в одном release | pinned release; stale check | на чтении; кэш браузера не канонический | release change |
| Агрегат мест `adm.seat_aggregate` | `adm.seat_allocation`, `adm.allocation_relation` | `seat-aggregation-v2` (эталон Stage02) | query_kind/context/inputs digest/rule_version | по запросу/кэш-снимок | изменение allocation/relation/accepted set; проверка тем же контрактом |
| Результат правил `adm.requirement_evaluation` | rule_set/nodes/exceptions/facts | `requirement_engine.py` | rule version/facts digest/algorithm | по запросу/снимок | изменение rules/facts; старые версии воспроизводимы |
| Распределение дисциплин/аналитика планов | curriculum revision/plan_component/classification_result | агрегаты по категориям/нагрузке | release/revision/taxonomy version | на чтении/периодически | изменение плана/классификации |
| Профили/рекомендации `car.recommendation` | test_result/attempt/algorithm/release/classification | версия алгоритма; relevance/rank/basis | algorithm_version/release/classification/version; active/stale/invalid | по запросу или сохранённый снимок | смена release/algorithm/классификации → stale/invalid |
| Поисковые документы/векторы | published release sources | текст + E5 модель | text/data/model/auth version/digest | заранее/фоном (H16.2) | изменение текста/данных/модели/прав → stale/invalid |
| Аналитические показатели `gov.analytics_metric` | analytics events + metric definition + release basis | формула/версия определения | metric version/period/release | периодически/на чтении | изменение событий/определения/release |
| Административные сводки | queue/tasks/conflicts/provenance coverage/access audit | counts/lists | snapshot/time | на чтении | обновление очередей/данных |

- **Полный vs инкрементальный пересчёт:** полный пересчёт — независимый эталон (оракул); инкрементальный/по зависимостям допустим только для release-bound производных и при сравнении с полным (H09.1: 97% снижение на стенде; H17.1: статическая таблица без версии устарела 100/100 и не дала стабильного выигрыша; H10.2: версия полномочий 0/100 утечек). Stage 04 должен проверить реальную нагрузку/стоимость; не оптимизировать всё заранее.
- `projection-rebuild` контракт фиксирует source/digest/algorithm/status/atomic swap/full oracle/access invalidation/rebuild after restore.

## 6. Проверки и ограничения

- Stage 03: contracts `semantic-search`, `projection-rebuild`; guard `projection_is_fresh`; PG prototype T11 freshness/auth (fresh only matching auth version; auth bump/stale → 0); mutation M18 killed; validator `derived_dependencies`/publication policy; negative tests.
- Исследование: H16.2 E5 на 25 вопросах без общих слов 16/25 против 0; предпочтение подготовленных векторов; но 24/25 unknown получили кандидатов — критерии достаточности не решены; H16.1/H16.3 отклонены; H17.1/H17.2/H17.3 отклонены; H20.2 +36% WAL.
- Ограничения: production search index/векторное хранилище/нагрузка на меняющемся корпусе не проверены; модель E5/веса не входят в публичный репозиторий; semantic search CONDITIONAL; `insufficient_evidence` threshold открыт; Directus/read views runtime BLOCKED; S15/S17 открыты.
