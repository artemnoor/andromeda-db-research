# Приём мест в DB2 по API V1 · CMP-07 и CMP-13

Базовая версия Product d9ba36fbc7878dc1e507c58019299e293adf2f62. После правок проверена рабочая копия. Синтетические проверки, без обращений к серверу и БД.

## Воспроизведение

Требование Research db-v2/stage-03/compatibility-matrix.csv, строки 8 и 14. DTO CompetitionPoolRecord из src/shared/api/schema.db2.d.ts содержит places и связи с предложениями. В нём отсутствуют доказательства полноты и непересечения. В исходнике src/features/catalog/admission-model.ts:439–447,548–566 клиент независимо суммировал значения для текста и графика.

FAIL до исправления. В before.log исходная проверка с 4 отказами из 6. В before-all.log расширенная проверка с 7 отказами из 9. Два потенциально пересекающихся пула по 40 дали 80 в карточной модели, таблице сравнения и модели PDF. Одиночный ноль привёл к «Бюджетные места не предусмотрены» в presentCompetition. Таблица 2026 года повторила данные 2025 года. Отчёт не сохранил область и заявлял актуальность на дату скачивания. После базового прогона добавлены проверки сохранения поведения DB1 для нуля и наличия строки при отсутствии ссылок в PDF.

## Наблюдаемые пути и гарантии

- Карточка app/routes/program-detail.tsx:123–124,170–180 получает значение и подпись через buildAdmissionSummary. При нескольких числовых пулах показано «Общая сумма не подтверждена», numericValue остаётся null. Для одного пула «Вместимость пула · 0 мест» сохраняет ноль и исключает отображение графика общего числа. Неизвестность, конфликт и отсутствие данных различаются. Связанные строки и резервный вывод по пулу квоты используют ту же подпись. Явные квоты остаются отдельными фактами.
- Сравнение app/routes/compare.tsx:155 использует AdmissionPlacesTable. Результат чужого года не попадает в ячейку, связанные строки и примечания этого года. Неподтверждённая кампания не даёт мест. Сохраняется область совместного набора.
- Сравнение и профтест используют comparisonReport. Год и область показаны рядом с фактами. Из сравнения передаётся activated_at проверенного выпуска, в PDF сохраняются ключ и время активации даже при отсутствии ссылок. Проверена модель отчёта. Защита при скачивании проверяется отдельно коллегой.
- presentCompetition в admission-results.ts ограничивает прежний вывод по нулю режимом DB1. Активного вызова в приложении при поиске не найдено.

## Проверки

PASS в after.log для промежуточного набора 92/92. PASS в final.log и shuffled.log для 115/115 из 13 файлов в каждом прогоне. В их числе 9 новых тестов одного файла tests/db2/admission-pools.test.tsx. PASS tsc.log и git diff --check. Файлы текущих изменений и контрольные суммы записаны в inputs.sha256.

Команды из frontend

~~~text
node node_modules/vitest/vitest.mjs run --config vitest.config.ts --reporter=verbose tests/db2/admission-pools.test.tsx
node node_modules/vitest/vitest.mjs run --config vitest.config.ts --reporter=verbose tests/db2/admission tests/unit/admission tests/components/admission tests/unit/comparison tests/unit/sharing tests/unit/prof-test-result-share tests/db2/pdf-release
node node_modules/vitest/vitest.mjs run --config vitest.config.ts --reporter=verbose tests/db2/admission tests/unit/admission tests/components/admission tests/unit/comparison tests/unit/sharing tests/unit/prof-test-result-share tests/db2/pdf-release --sequence.shuffle --sequence.seed=513
node node_modules/typescript/bin/tsc --noEmit
~~~

PARTIAL для полного CMP-07/CMP-13. Клиент теперь не вычисляет неподтверждённое общее число мест. Для подтверждённых итогов с query_kind, контекстом, границами и полнотой нужен отдельный сертифицированный ответ. Браузер, реальный корпус, установка с нуля, публикация и проверка SDK в этот локальный прогон не входят.
