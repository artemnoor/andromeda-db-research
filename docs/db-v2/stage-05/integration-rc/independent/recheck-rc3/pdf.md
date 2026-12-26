# RC3. Сверка выпуска МГТУ при выгрузке PDF

База Product d9ba36fbc7878dc1e507c58019299e293adf2f62. Локальная проверка затронутого frontend. Её результаты относятся к рабочей копии. В этой же копии параллельно шли изменения ADM.

В app/routes/compare.tsx пользователь запрашивает PDF через src/shared/sharing/share-actions.tsx из уже полученной модели сравнения. Проверка при фокусе и по таймеру не исключала выгрузку после отзыва. В src/features/prof-test/result-share-panel.tsx используется тот же downloadReport. В профтесте перед этим есть проверка сравнения и динамическое чтение ссылки. В обоих случаях загрузка шрифтов и генерация PDF занимают время. Поиск downloadReport и createObjectURL в app и src подтвердил единое место передачи PDF браузеру.

В src/shared/sharing/download-report.ts для DB2 до загрузки шрифтов и после сериализации PDF вызывается getActiveRelease с проверкой ключа отчёта. Штатный клиент сверяет режим и источник и запрашивает /api/v1/release с no-store. При ошибке или несовпадении активного выпуска браузер не получает URL и команду скачивания. Ссылка профтеста читается после загрузки шрифтов и повторно перед выдачей, если она попала в файл. Отзыв ссылки во время последней проверки блокирует файл. Для DB1 новые запросы отключены.

Новые тесты используют синтетическую модель сравнения, подмену getActiveRelease, настоящие локальные шрифты и jsPDF, jsdom и перехват создания URL и click. До исправления при отзыве или замене выпуска как до запуска, так и при загрузке шрифта возникал один click в каждом случае. Общий исход до правки — 6 отказов, 1 успех. Дополнительный тест ссылки моделирует её истечение внутри добавленного запроса, которого на базе ещё не было. После исправления 7/7 PASS, при перемешивании 57/57 PASS в семи файлах, включая эти же семь тестов. Проверка TypeScript PASS.

Команды из frontend. Первый запуск до и после изменения рендерера отражён в before.log и after.log. Перемешивание и типы отражены в shuffle.log и types.log.

~~~sh
node node_modules/vitest/vitest.mjs run --reporter=verbose tests/db2/pdf-release.test.ts
node node_modules/vitest/vitest.mjs run --reporter=verbose --sequence.shuffle --sequence.seed=513 --maxWorkers=3 tests/db2/pdf-release.test.ts tests/db2/prof-created-link.test.tsx tests/db2/prof-live.test.tsx tests/db2/profiles.test.tsx tests/components/live-publication.test.tsx tests/components/prof-live-legacy.test.tsx tests/unit/comparison-api.test.ts
node node_modules/typescript/bin/tsc --noEmit --pretty false
~~~

Граница подтверждения — последнее полученное состояние API. Последующий отзыв не удаляет уже переданные файлы. Реальный compat.withdraw, браузер и установку с нуля этот набор не проверяет.
