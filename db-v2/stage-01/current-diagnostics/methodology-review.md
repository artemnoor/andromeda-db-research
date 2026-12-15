# Ревью методологии SQL-диагностики Stage 01

Объект: 39 запросов из `current-diagnostics/queries.sql` (и их исторические результаты в `../data-quality/results/`), выполненные на PostgreSQL 16.12 после чистого импорта checked-in bundle `bmstu-2026` (release `bmstu-2026:296d966d…:bmstu-2026-bundle-v5`). Все запросы выполнялись в READ ONLY транзакции; исходные результаты не изменялись.

## 1. Общие выводы

1. **Основная масса запросов корректна для одно-релизного снимка.** Проверены JOIN, GROUP BY, обработка NULL, `count(*)` vs `count(column)`, фильтры и заголовки. Подтверждённые контрольными наборами недостатки перечислены ниже; они относятся к диагностическому инструменту, а не к продукту.
2. **Общее ограничение: запросы к данным не фильтруют активный выпуск.** В checked-in БД после чистого импорта один выпуск, поэтому числа historical v3 и current v5 не смешиваются. При двух и более выпусках `DQ02`, `DQ04`, `DQ13`, `DQ14`, `DQ22`, `DQ32`, `DQ40`–`DQ43`, `DQ50`–`DQ52`, `DQ60`–`DQ65`, `DQ71`–`DQ74` начнут считать строки всех выпусков (подтверждено CT02, CT04). Для мультирелизной БД добавлять `release_id = (select release_id from active_data_release where slot_key='active')` или CTE `active_release`.
3. **DQ14:** заголовок «Открытые ручные проверки» не соответствует запросу — нет `WHERE status='open'`; в текущих данных все строки `open`, поэтому результат исторического снимка не пострадал, но при появлении `resolved`/`dismissed` запрос их включит (CT05).
4. **DQ21:** для `study_plans` алиасы `null_hours`, `null_credits`, `null_semester`, `null_chair` переиспользуют имена колонок `curriculum_items`; фактически они считают `total_academic_hours`, `semester_count`, `education_year`, `profile_name_in_plan`. Заголовок/семантика столбцов вводят в заблуждение (CT06).
5. **DQ70:** заголовок обещает «ON DELETE / ON UPDATE», но запрос группирует только `confdeltype` (ON DELETE); `confupdtype` отсутствует (CT14).
6. **DQ51:** использует `NOT IN (SELECT offering_id ...)`; при появлении NULL в подзапросе результат `offerings_without_pool` становится 0. В текущей схеме `offering_id` NOT NULL, поэтому текущий результат верен, но запрос хрупкий; рекомендуется `NOT EXISTS` (CT10).
7. **DQ50:** `sum_over_links = 10758` — намеренно наивный JOIN для демонстрации риска, а не фактическая сумма мест UI; это подтверждено контрольным набором CT09. Формулировки должны явно называть число диагностическим, а не фактическим.
8. **DQ72:** проверяет только hardcoded список из 23 канонических таблиц; 57 из 67 таблиц с `release_id` не покрыты guard-триггерами (включая 35 evidence/source-таблиц). Для P-01 использован отдельный широкий запрос; DQ72 — частичная проверка (CT15).
9. **DQ65/DQ66 в текущем импорте пусты (0 строк)**, потому что classification не входит в checked-in bundle. Это не означает отсутствие проблем классификации: historical v3 содержит 14 915 фактов и 4 240 `needs_review`; для проверки текущего релиза требуется отдельный импорт classification.
10. **DQ60/DQ61/DQ62 интерпретируются в контексте версии:** historical v3 — 498 артефактов (458 saved, 24 privacy, 12 omitted, 4 not_captured), текущий bundle — 551 артефакт (523 omitted_by_user_request, 24 privacy, 4 not_captured), поэтому `saved=0` в текущем импорте отражает санитизацию bundle, а не потерю в historical copy.

## 2. Построчное ревью 39 запросов

Статусы: **OK** — замечаний нет; **OK\*** — корректно при текущих данных/одном релизе, есть ограничение; **DEFECT** — подтверждённый дефект диагностического SQL; **INTENTIONAL** — намеренно демонстрационный запрос.

| DQ | Назначение | Статус | Проверка/замечание |
| --- | --- | --- | --- |
| DQ01 | Дубли кодов/названий направлений | OK | GROUP BY code/name, HAVING >1; контроль не требуется. |
| DQ02 | Дубли кодов программ | OK* → DEFECT multi-release | Для одного релиза PASS (CT01); без release-фильтра смешивает выпуски (CT02). |
| DQ03 | Дубли official_code/пустые атрибуты кафедр | OK | NULL/trim обработаны; UNION all согласован. |
| DQ04 | Программы без плана/несколько планов | OK* | Подзапросы коррелируют по program_id; нет release-фильтра (общее ограничение). |
| DQ05 | Дубли строк плана | OK | Нормализация lower/regexp, coalesce NULL; count(*) корректно. |
| DQ06 | Дубли артефактов по sha256/URL | OK* | `coalesce(final_url, requested_url)`; 133 одинаковых URL — ожидаемые ссылки на один ресурс, а не обязательно дубли; интерпретировать с осторожностью. |
| DQ07 | Дубли source_relationships/evidence | OK | count(*)/sum(cnt-1) согласованы; NULL locator coalesce. |
| DQ10 | Несвязанные ключи source_relationships | OK* | Полиморфный список таблиц; не покрывает все возможные target-таблицы; отсутствие release-фильтра. |
| DQ11 | Привязка предложений к каталогу/кафедре | OK | `count(column)` игнорирует NULL; контроль CT03 PASS. |
| DQ12 | Планы: статус/расхождение кодов | OK | LEFT JOIN/conditional counts; NULL не смешивается с 0. |
| DQ13 | Покрытие канонических строк evidence | OK* → DEFECT multi-release | Один релиз — корректно; два релиза смешиваются (CT04). |
| DQ14 | Открытые manual_review | DEFECT | Нет фильтра `status='open'`; resolved попадает в выдачу (CT05). |
| DQ15 | Деревья требований: сироты/пустые/дубли | OK | Проверены NOT EXISTS/агрегаты; release-фильтр отсутствует. |
| DQ20 | Пустые значимые поля | OK | `trim`/NULL; учитывает пустые строки. |
| DQ21 | Пустые значения в планах/строках | DEFECT | Алиасы study_plans не соответствуют фактическим колонкам (CT06). |
| DQ22 | NULL/zero в местах, стоимости, баллах | OK | NULL и 0 разделены; P-22 была ошибкой интерпретации, не SQL (CT07). |
| DQ30 | Диапазоны часов/семестров/ЗЕТ | OK | min/max и OUT-OF-RANGE; NULL не учитываются в min/max, но out_of_range по NULL не срабатывает. |
| DQ31 | Диапазоны/отрицательные значения | OK | Смешение min(minimum_score) и max(maximum_score) для historical корректно для диапазона; release-фильтра нет. |
| DQ32 | Периоды действия/метки | OK | NULL и inverted period разделены; CT08 PASS; release-фильтра нет. |
| DQ33 | Ядро без temporal-полей | OK | Проверка information_schema по списку 12 таблиц. |
| DQ40 | Пулы по областям/дубли логических групп | OK* | Коррелированный подзапрос по scope_level; нет release-фильтра; NULL funding/quota coalesce. |
| DQ41 | Противоречия стоимости | OK* | Группировка direction_code/year/category; нет release-фильтра; `count(distinct amount)` игнорирует NULL, но NULL amount не конфликт. |
| DQ42 | Противоречия статистики/направлений | OK* | GROUP BY включает nullable колонки через coalesce; `count(distinct)` игнорирует NULL корректно; нет release-фильтра. |
| DQ43 | Расхождения кодов/кафедр | OK* | `ilike '%' || chair_name || '%'` может дать ложное совпадение подстроки; release-фильтра нет; результат 13 — верхняя оценка. |
| DQ50 | Потенциальное повторное суммирование мест | INTENTIONAL | `sum_over_links` намеренно умножает places; CT09 PASS; не использовать как фактическую сумму. |
| DQ51 | Покрытие предложений пулами/пулы без связей | OK* | CT11 PASS; `NOT IN` хрупок к NULL (CT10); в схеме NOT NULL. |
| DQ52 | Неоднозначная принадлежность кафедрам | OK* | count(DISTINCT) по release-scoped id; нет release-фильтра; `relation_type is null or =''`. |
| DQ60 | Статусы хранения артефактов | OK | NULL/0 разделены; `fetched_at` — фактическая колонка БД; historical vs current версии различаются. |
| DQ61 | Свидетельства: locator/quote/claim/observed_at | OK | CT12 PASS; пустая строка цитаты считается отсутствием; release-фильтра нет. |
| DQ62 | Наблюдения без artifact | OK | CT13 PASS; left join/count filter; release-фильтр отсутствует. |
| DQ63 | Сведения о выпуске/импорте | OK | Возвращает строки data_releases; при нескольких выпусках нужно явно выбирать активный. |
| DQ64 | Сверка ссылок/manual review | OK* | Проверяет только известный список таблиц; release-фильтра нет; заголовок «known_tables» точен. |
| DQ65 | Классификация: статусы/confidence | OK* | На текущем bundle 0 строк (classification не импортирована); historical v3 применим. |
| DQ66 | Одинаковые названия с разными категориями | OK* | На текущем bundle возвращает строку 0/0 (пустая классификация); интерпретировать с DQ65. |
| DQ70 | ON DELETE / ON UPDATE FK | DEFECT | Группирует только confdeltype (ON DELETE); on_update отсутствует (CT14). |
| DQ71 | Триггеры public | OK | Возвращает 19 не-internal triggers; совпадает с pg_trigger. |
| DQ72 | Канонические таблицы без immutability trigger | OK* (partial) | Hardcoded 23-name список; не покрывает 57/67 release-scoped таблиц (CT15). |
| DQ73 | Расхождения release_id (выборочно) | OK* | Проверяет 6 пар связей, а не все FK; заголовок «выборочно» точен. |
| DQ74 | Сводка по сущностям | OK* | count(*) по таблицам; нет release-фильтра; subject_classifications=0 в текущем импорте. |

## 3. Контрольные наборы

- Скрипт: `sql-control-tests/sql_control_tests.py` (PostgreSQL 16, отдельная одноразовая БД, схема public пересоздаётся на каждый тест).
- Результаты: `sql-control-tests/sql-control-test-results.json`, `sql-control-tests/README.md`.
- Выполнено **15** контрольных сценариев: **8 PASS**, **6 FAIL_KNOWN**, **1 INFO_SCOPE_PARTIAL** — см. `sql-control-tests/sql-control-test-results.json`; статусы выставлены по независимому эталону, а не по выводу самого запроса. FAIL_KNOWN фиксируют дефекты диагностического SQL; они не изменяют исходные historical-результаты и не являются дефектами продукта.

## 4. Рекомендуемые исправления диагностических запросов

```sql
-- Общий приём: активный выпуск
WITH active AS (
  SELECT release_id FROM public.active_data_release WHERE slot_key = 'active'
)
-- DQ02: добавить WHERE ep.release_id = (SELECT release_id FROM active)
-- DQ13: для каждой таблицы считать только строки release_id из active и bridge с тем же release_id
-- DQ14: WHERE status = 'open'
-- DQ21 (study_plans): отдельные алиасы
select 'study_plans' as scope,
       count(*) filter (where total_academic_hours is null) as null_total_hours,
       count(*) filter (where semester_count is null) as null_semester_count,
       count(*) filter (where education_year is null) as null_education_year,
       count(*) filter (where profile_name_in_plan is null or trim(profile_name_in_plan)='') as null_profile_name
from study_plans;
-- DQ51: заменить NOT IN на NOT EXISTS
select (select count(*) from program_offerings o where not exists
          (select 1 from competition_pool_offerings po where po.offering_id = o.id)) as offerings_without_pool, ...
-- DQ70: добавить case confupdtype ... as on_update и group by 1,2
```

## 5. Итог

Методология в целом воспроизводима; выявленные дефекты диагностического SQL (DQ02/DQ04/DQ13/DQ14/DQ21/DQ50/DQ51/DQ70/DQ72) задокументированы, проверены контрольными наборами и не скрываются. Для Stage 02 использовать исправленные версии запросов с фильтром активного выпуска; historical v3 и current v5 результаты не смешивать.
