# H11 · Независимая установка и демо · PASS

27 декабря 2026 года, Windows, PowerShell 7.7.0. Ветка codex/db2-integration-rc. Product `f97741b9005de65b7619ad95d8597e281f1d1d9c`, Research `217f91eac0d9d49d146785510f77647cf978863c`. Оба HEAD совпали с ls-remote. Полные клоны без alternates и promisor прошли fsck. До и после отслеживаемые файлы чистые.

Python 3.11.9, Node 22.13.0, npm 10.9.2, uv 0.11.28, PostgreSQL 16.12. Выделены отдельные TEMP и TMP, задан ANDROMEDA_DB2_PG_BIN. Установка и demo завершились с кодами 0 и 0. SDK 0.4.0rc11, миграция 0037_evidence_order. Обе сборки wheel совпали, SHA-256 `9a8168861ab7c86323743bcc976bec340385b2e387e5cb3a05cc4adcaa77cb57`. Содержимое 224 файлов пакета в виртуальной среде совпало с архивом.

На восьми демонстрационных карточках и наборе МГТУ сценарий занял 227,578 с. Браузер выполнил 71 проверку и получил 465 ответов за пять сеансов, включая восстановленный. У каждого ответа отмечены db2 и no-store. Ошибок страницы и запрещённых обращений нет. Отдельно прошли 840 HTTP-запросов без ошибок.

Сверка nn-rpis-2025 показала три выпуска. Исходный `8b551c94-bfe2-459e-8fd2-201f7838afbe` содержал «Титул, D27:D30». Публикация `f00fc0e7-a592-4d84-8b58-6f05f7bbd8d7` дала «План!A63:CY71». После отзыва другой карточки nn-rpis-2024 текущим стал `450c0743-2403-4874-98b7-5f29ded09655`. Его видит и восстановленное приложение. SHA-256 документа одинаков на всех трёх шагах. В operations.json поле example.after относится к состоянию после отзыва.

Повторная поставка и восстановление охватили 217 таблиц. При остановке БД три GET и один POST вернули 503, устаревших ответов нет. Время до проверенных ответов на восстановленном стенде 21,004 с. Прежняя сессия отклонена, одна операция после копирования ожидаемо отсутствует. Это измерение стенда. Полный корпус и production здесь не оценивались.

## Воспроизведение

В новом каталоге задайте также PYTHONUTF8=1 и PYTHONDONTWRITEBYTECODE=1. Команды приведены относительно этого каталога. В independent.json приведены коды выхода и девять SHA-256.

~~~powershell
git ls-remote --exit-code https://github.com/artemnoor/andromeda.git refs/heads/codex/db2-integration-rc
git clone -c core.autocrlf=false --branch codex/db2-integration-rc https://github.com/artemnoor/andromeda.git product
git -C product rev-parse HEAD --is-shallow-repository
git -C product status --porcelain --untracked-files=no
git -C product fsck --full
git ls-remote --exit-code https://github.com/artemnoor/andromeda-db-research.git refs/heads/codex/db2-integration-rc
git clone -c core.autocrlf=false --branch codex/db2-integration-rc https://github.com/artemnoor/andromeda-db-research.git research
git -C research rev-parse HEAD --is-shallow-repository
git -C research status --porcelain --untracked-files=no
git -C research fsck --full
python product/backend/db_v2/install_lab.py --research research --out setup
& product/backend/.venv/Scripts/python.exe -B research/docs/db-v2/stage-05/integration-rc/accept.py --product product --setup setup --step demo --out results/demo
git -C product status --porcelain --untracked-files=no
git -C research status --porcelain --untracked-files=no
~~~
