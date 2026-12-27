# H8 · Независимый запуск Quickstart

**PASS** для установки и автоматической демонстрации. Независимый агент проверил два новых полных клона на общем компьютере. Системные инструменты и кеши пакетов могли использоваться повторно. Ручное прохождение, полный корпус, вся матрица H и допуск владельца в эту проверку не входят.

С 2026-12-27T03:17:19.2354084Z по 2026-12-27T03:22:59.0738030Z UTC. Установка заняла 69.645 с, demo 218.871 с. Оба кода выхода равны нулю.

* Product `1b4275be1fd823471767a46f5cd928d724f50edd`
* Research `2b6a5099c5564ccc1a1b791bd04c09691bba153b`
* PostgreSQL 16.12, SDK 0.4.0rc9, миграция `0035_taxonomy_order`. Две сборки wheel совпали. SHA-256 файла `e017e8d815a0c5368ab9f5ae30cde57ea0c23c2e8a6929d8003e315a5fcd8be6`.

До установки и после демо для каждого клона сверены URL origin, SHA HEAD и ветки через `git ls-remote origin refs/heads/codex/db2-integration-rc`. Проверки `git status --porcelain` и `git fsck --full` прошли. История полная по `git rev-parse --is-shallow-repository`. Внешних хранилищ объектов через alternates нет.

## Наблюдения

* Восемь карточек, FastAPI и собранный frontend. В серии из 840 HTTP-запросов ошибок нет. Chromium прошёл 69 проверок, включая редактор и повторное чтение после восстановления. Ошибок страниц и запрещённых запросов нет.
* После публикации у `nn-rpis-2025` координата изменилась с `Титул, D27:D30` на `План!A63:CY71`. Учебный план совпал. Сценарий проверил прежний ответ после перезапуска, историю и отзыв.
* Повторная загрузка и восстановление в пустой кластер дали тот же снимок 217 таблиц. До проверки ответов прошло 19.649 с. Старая сессия отклонена. Одна команда отката, подтверждённая после резервного копирования, ожидаемо отсутствовала. Повторная выдача команды вернула прежнее содержание за 0.255 с. Это наблюдения стенда без утверждённых RPO и RTO.

## Воспроизведение

PowerShell 7 в пустом каталоге. Утилиты PostgreSQL 16.12 должны быть первыми в PATH текущего процесса. Предварительные требования перечислены в Product, backend/db_v2/INTEGRATION.ru.md.

~~~powershell
$work = (Get-Location).Path
$env:TEMP = $env:TMP = (New-Item -ItemType Directory tmp-install).FullName
$branch = 'codex/db2-integration-rc'
git clone -q --branch $branch https://github.com/artemnoor/andromeda.git product
git clone -q --branch $branch https://github.com/artemnoor/andromeda-db-research.git research
$p = (Resolve-Path product).Path
$r = (Resolve-Path research).Path
$rc = "$r/docs/db-v2/stage-05/integration-rc"
$env:ANDROMEDA_DB2_PG_BIN = Split-Path (Get-Command postgres.exe).Source
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
python "$p/backend/db_v2/install_lab.py" --research $r --out "$work/setup"
$py = "$p/backend/.venv/Scripts/python.exe"
$run = @('-B', "$rc/accept.py", '--product', $p, '--setup', "$work/setup")
& $py @run --step demo --out "$work/results/demo"
~~~

## SHA-256 локальных доказательств

* `setup/installation.json` — `919ea2e87c7216539b6d78c802be24c044c6bffc2e0b5055071f65d46c58930b`
* `results/demo/run.json` — `c0d03dbaa71a9a3cc6d0795abbe238dbe464937c29f62426bcb850afb0387a54`
* `results/demo/demo/operations.json` — `68291648c482ed04445fec876757e36c0786e86b627a3e0774c31fb5cf8e5968`
* `results/demo/demo/table-hashes.json` — `cea471be448412a63fb6b337109d0eb7e0fec472bc9744c2ec12ac6ea04b70ae`
* `results/demo/demo/after.json` — `6b553bbfd587dcc936e43aa94b66627afd900292b08fc22e2ef0b97d363679b5`
* `results/demo/demo/applicant.json` — `4d6901b417015b001f4e32118b6c9c8a7b12be1ca1873bf26a2bb0db3c329e3c`
* `results/demo/demo/editor.json` — `50042effb5540b529fbd8f1cc41b7fd72b2c920cea8d098538afcf068e784bcd`
* `results/demo/demo/sources.json` — `690461caad8d8801e3e98c7088ffd60ee98d43fed807a0b557dd9d463c3c131d`
* `results/demo/demo/restored.json` — `5a62a9a76be784019f1d27aa727c640309e179779cbf8605df32a89bdea43a9f`
