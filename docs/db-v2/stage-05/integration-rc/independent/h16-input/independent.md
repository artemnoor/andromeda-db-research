# Независимая установка и демо G/H · 27.12.2026

Отдельный ИИ-разработчик проверил опубликованную пару на Windows по Product `backend/db_v2/INTEGRATION.ru.md` и Research `docs/db-v2/stage-05/integration-rc/README.md`. Получил с GitHub два полных клона ветки `codex/db2-integration-rc`. Окружения приложения, исторических проверок и временные базы новые. Системные инструменты и локальные кэши пакетов и Chromium доступны. Проверка не охватывает загрузку без кэшей, полный корпус, нагрузку, другие группы приёмки, работу реальных редакторов или решение владельца.

- Product `3e189f1849e4ff88dfe6d349d368d84875b800c6`
- Research `f7589f5b8cb8c163571c8b4dc0ab78b6f928cfd0`

Из нового каталога с коротким путём, с PostgreSQL 16.12 в PATH и отдельными TEMP и TMP, без настроек PG*. В каждом клоне сверены `git rev-parse HEAD`, `git ls-remote origin refs/heads/codex/db2-integration-rc`, `git fsck --full` и `git status --porcelain`.

~~~powershell
$branch = 'codex/db2-integration-rc'
git -c core.longpaths=true clone -q -b $branch https://github.com/artemnoor/andromeda.git product
git -c core.longpaths=true clone -q -b $branch https://github.com/artemnoor/andromeda-db-research.git research
$p = (Resolve-Path product).Path
$r = (Resolve-Path research).Path
$work = $PWD.Path
$rc = "$r/docs/db-v2/stage-05/integration-rc"
$env:ANDROMEDA_DB2_PG_BIN = Split-Path (Get-Command postgres.exe).Source
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
python "$p/backend/db_v2/install_lab.py" --research $r --out "$work/setup"
$py = "$p/backend/.venv/Scripts/python.exe"
& $py -B "$rc/accept.py" --product $p --setup "$work/setup" --step demo --out "$work/results/demo"
~~~

**Установка PASS.** Первая попытка, 70,539 с. Две сборки SDK 0.4.0rc14 совпали. SHA-256 wheel `af662f3ce24b2ad105795f8d1b6f220d856f9941fc504c3f17cea5db86ca26f4`. Дополнительно сравнил 233 файла пакета в site-packages побайтово с wheel и три контрольные суммы зависимостей с квитанцией.

**Замечание к документации.** На проверенном SHA Research нет файла `docs/db-v2/stage-05/integration-rc/REPORT.md` по ссылке из Quickstart. Для выбора версии использованы переданные полные SHA. Исправлений в клонах не потребовалось.

**Самостоятельная проверка API PASS.** Во время демо дополнительно выполнил GET `/api/v2/programs?organization=nn&q=09.03.04&year={year}`. До отзыва за 2024 год нашлась только nn-rpis-2024, за 2025 год обе nn-pip-2025 и nn-rpis-2025, за 2099 год список пуст. После браузерного действия редактора поиск за 2024 год пуст, GET снятой карточки возвращает 404. За 2025 год обе карточки остались, GET nn-rpis-2025 возвращает 200.

**Демо PASS.** За 262,953 с шаг demo прошёл без перезапуска команды. На схеме `0041_delivery_deadline` загружены 8 карточек 4 вузов и отдельный академический набор МГТУ. В HTTP-серии 840 уникальных запросов, 720 замеров операций, 0 ошибок. Пять браузерных серий прошли 80 проверок с учётом повторов, без ошибок страницы и запрещённых обращений. Редактор уточнил координату nn-rpis-2025 с «Титул, D27:D30» на «План!A62:CY72». План сохранился. При повторной поставке, восстановлении и восстановлении со снятием сверены по 218 таблиц. После восстановления исходная сессия отклонена. Одна контрольная операция после резервной копии в ней отсутствовала. До проверенных ответов прошло 23,06 с на этом стенде. У восстановленной выдачи 7 программ, расхождений по фасетам, карточкам и планам нет.

**Завершение PASS.** Обе вершины повторно сверены с GitHub. Рабочие деревья чисты по Git, в том числе проверены неотслеживаемые файлы без игнорируемых. После выхода сценария не осталось его процессов PostgreSQL, Python, Node или Chromium, временных каталогов сценария и слушателей на наблюдавшихся портах. Версии, SHA-256 квитанций и результаты приведены в [independent.json](independent.json). Местные журналы, приватные данные и исходные квитанции в отчёт не включены.
Число запросов в HTTP-серии отличается от числа замеров, поскольку каждый из 120 замеров compare запрашивает две карточки за 2024 и 2025 годы (timing.py, строки 61–62). Итого 600 одиночных запросов и 240 запросов сравнения.
