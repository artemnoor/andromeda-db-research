# Stage 02.1 — Семантика времени и изменений

> Инварианты: `INV-TMP-001…003`, `INV-PUB-001/002`. Исполнение: `validation/temporal_identity.py`; тесты `tests/test_temporal_identity.py`, `tests/test_property_metamorphic.py`, `tests/test_publication.py`.

## 1. Различаемые времена

| Понятие | Поле/атрибут | Вопрос |
|---|---|---|
| Период действия | `valid_from`/`valid_to` или `valid_period` | Когда значение/связь действовали? |
| Наблюдение источником | `observed_at` / `fetched_at` / `source_published_at` | Когда источник/система наблюдала или опубликовала? |
| Получение/регистрация в Андромеде | `recorded_at` | Когда Андромеда узнала/записала? |
| Редакционное решение | `decided_at` | Когда редактор принял решение? |
| Публикация в Андромеде | `published_at` / `retracted_at` | Когда опубликовано/отозвано? |
| Время знания в запросе | `known_at` | Что система знала на эту дату? |

**Запрещено** подменять отсутствующее `recorded_at` временем `observed_at`, `created_at` или `published_at`. `known_at()` использует только явное поле знания; запись без времени получения не считается известной.

## 2. Контракт интервалов

- Период действия — полуоткрытый `[valid_from, valid_to)`: начало включительно, окончание исключительно.
- `valid_from == valid_to` — валидный **пустой** интервал (никогда не активен), а не ошибка.
- `valid_from > valid_to` — ошибка `INVALID_INTERVAL` / `ValueError` в агрегаторе.
- Неизвестная граница (отсутствует дата и нет явного флага) — `unknown`, не бесконечность. Явная открытая граница — только `open_start: true` / `open_end: true`.
- `valid_from`/`valid_to` (даты) достаточно для периода действия; событийные времена (`observed_at`, `recorded_at`, `decided_at`, `published_at`, `retracted_at`) — timezone-aware `datetime`; в пределах одного дня порядок сохраняется, дата не округляет время.

Семантика синхронизирована между `temporal_identity._within` и `place_aggregation._period_status`: отсутствующая граница без `open_start/open_end` → `unknown` и в темпоральном эталоне, и в агрегаторе мест; открытая граница выражается явно.

## 3. Вопросы и функции

1. **Что действовало на дату `V`?** `value_at(assertions, V)` — текущий принятый взгляд (superseded/retracted/draft исключаются; пересечение разных accepted-значений → `contradictory`; неизвестный период → `unknown`, причина `valid_period_unknown`).
2. **Что было известно Андромеде на дату `K`?** `known_at(records, K)` — только `recorded_at <= K`; отсутствие `recorded_at` не заменяется наблюдением/созданием.
3. **Что было опубликовано на дату `K`?** `published_at(publications, K)` — событийные `published_at <= K`, исключая отозванные `retracted_at <= K`; статус `retracted` без времени отзыва не считается активной публикацией.
4. **Как информация изменилась?** `retro_correct(records, correction)` добавляет новую версию с `recorded_at` и `supersedes`, **не изменяя** старую запись/её статус; `history(records)` возвращает версии в детерминированном порядке.
5. **Комбинированный бивременной вопрос:** `bitemporal_value_at(assertions, valid_at, known_at)` (и `value_at(..., known_at=...)`) — какое значение считалось действующим на `valid_at` согласно знаниям на `known_at`.

**Пример D1 (наблюдение ≠ знание):** факт действует с 1 сентября; источник опубликовал 5 сентября; Андромеда получила 10 сентября; редактор подтвердил 12 сентября; опубликовано 15 сентября. На 7 сентября `known_at` пуст, хотя `observed_at`/`source_published_at` уже существуют. Все времена хранятся раздельно.

**Пример D2 (бивременной запрос):** 1 января известно 500 000; 10 сентября получено ретро-исправление: с 1 января правильно 520 000. Для даты действия 1 марта: по состоянию знания на 1 июня — 500 000; на 1 октября — 520 000. Оба ответа воспроизводятся из сохранённых версий (`test_defect_d2_combined_bitemporal_query`).

**Версии статусов (D3):** `status_history`/`superseded_at`/`retracted_at` позволяют восстановить не только значение, но и прежний статус/контекст на прошлую дату. Новая корректировка не переписывает старую запись; `_effective_status_at` учитывает `supersedes` только после `recorded_at` корректировки.

## 4. Сценарии и ожидаемое поведение

| Сценарий | Модель |
|---|---|
| Цена меняется с будущей даты | Две версии с разными `valid_from`; будущая известна по `recorded_at`; `value_at` до/после даты даёт разные значения |
| Документ опубликован после начала действия | `valid_from` (действие) и `published_at` (публикация) независимы |
| Ошибка обнаружена спустя месяцы | Новая версия с `recorded_at`; `bitemporal_value_at` до/после даты знания даёт старую/новую |
| Ретро-исправление | Новая версия с `valid_from` в прошлом и `supersedes`; старая восстанавливается на прошлую дату знания |
| Несколько событий в один день | Timezone-aware timestamps: публикация 09:00, отзыв 10:00, повторная публикация 11:00 различаются |
| Отзыв и повторная публикация | `retracted_at` исключает запись с момента отзыва; новая запись публикуется отдельно |
| Отмена ошибочного решения | История статусов/публикаций сохраняется; текущее состояние пересчитывается, прошлое — нет |
| Смена подразделения/правила/количества мест | Новые версии/отношения с периодом; старые сохраняются |
| Неизвестная граница | `unknown`; явная открытая граница — `open_start`/`open_end` |

## 5. Инварианты

- **INV-TMP-001:** полуоткрытый интервал; `start ≤ end`, если обе границы известны; `start=end` — пустой интервал; открытая граница только явно; unknown ≠ infinity; период действия и время знания разделены.
- **INV-TMP-002:** ретро-исправление добавляет версию; предыдущее значение/статус/контекст знания сохраняются; `bitemporal_value_at` воспроизводит оба ответа; отсутствие `recorded_at` не заменяется наблюдением.
- **INV-TMP-003:** событийные времена согласованы: `recorded_at ≥ observed_at`, `decided_at ≥ observed_at` (если применимо), `published_at ≥ decided_at` (если применимо); порядок в пределах дня сохраняется; аномалии фиксируются, а не нормализуются молча.
- **INV-PUB-001/002:** активный выпуск один в области; публикация/отзыв сохраняют решение/основание/историю.

## 6. Проверки (фактические)

`test_temporal_identity.py`: `test_temporal_fixture_questions`, `test_unknown_period_is_not_always_valid`, `test_future_change_and_publication_times_differ`, `test_retroactive_correction_preserves_old_knowledge`, `test_contradictory_values_are_not_silently_chosen`, `test_interval_validation_and_empty_interval`, `test_interval_boundaries_half_open`, `test_unknown_bounds_distinct_from_open_bounds`, `test_defect_d1_observation_is_not_knowledge_time`, `test_defect_d2_combined_bitemporal_query`, `test_defect_d3_status_versions_and_publication_context_preserved`, `test_defect_d5_event_times_same_day_not_rounded`, `test_republish_and_retraction_month_boundaries`, а также identity-тесты. Property/metamorphic: `test_historical_correction_preserves_past_knowledge`, `test_known_time_never_falls_back_to_observed`.

Мутационное тестирование (`raw-results/mutation-testing/`): M11 (подмена времени знания наблюдением) и M12 (потеря истории при коррекции) убиты.

## 7. Ограничения

- Это концептуальный reference; логическая архитектура — Stage 03, экспериментальная проверка — Stage 04, физическая реализация bitemporal/transaction-time, индексы, retention и WAL — Stage 05 (не проектируется здесь).
- Текущие NULL-периоды в исходных данных (340/940/311/783 и др.) требуют разметки `unknown`/open на Stage 03/04 (P-09/Q-008).
- Событийные метки требуют timezone-aware datetime; date-only для событий трактуется как полночь UTC только для совместимости фикстур и не даёт внутридневной точности.
