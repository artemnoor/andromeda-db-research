# Независимая установка и демо DB 2.0 · 27.12.2026

Проверку провёл отдельный ИИ-агент с новыми полными клонами GitHub, отдельными окружениями Python, установкой зависимостей frontend и одноразовым кластером. Обычные кэши пакетов и браузера разрешены. Охват ограничен установкой и автоматическим демо. Полный корпус, нагрузка, участие редакторов и решение владельца о запуске требуют отдельных доказательств.

## Воспроизведение

В Windows с PowerShell 7 и PostgreSQL 16.12 в PATH применены первый блок Product backend/db_v2/INTEGRATION.ru.md и шаг demo Research docs/db-v2/stage-05/integration-rc/README.md. Для результатов и временных файлов выбран отдельный каталог рядом с клонами. Из нового короткого каталога выполнены эквивалентные команды.

~~~powershell
$branch = 'codex/db2-integration-rc'
git clone --branch $branch https://github.com/artemnoor/andromeda.git product
git clone --branch $branch https://github.com/artemnoor/andromeda-db-research.git research
foreach ($repo in 'product','research') {
  git -C $repo ls-remote origin "refs/heads/$branch"
  git -C $repo rev-parse HEAD
  git -C $repo status --porcelain
  git -C $repo fsck --full
}
$work = (Get-Location).Path
$env:TMP = $env:TEMP = (New-Item -ItemType Directory tmp).FullName
$p = (Resolve-Path product).Path
$r = (Resolve-Path research).Path
$rc = "$r/docs/db-v2/stage-05/integration-rc"
$env:ANDROMEDA_DB2_PG_BIN = Split-Path (Get-Command postgres.exe).Source
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
python "$p/backend/db_v2/install_lab.py" --research $r --out "$work/setup"
if ($LASTEXITCODE) { throw 'setup failed' }
$py = "$p/backend/.venv/Scripts/python.exe"
& $py -B "$rc/accept.py" --product $p --setup "$work/setup" --step demo --out "$work/results/demo"
if ($LASTEXITCODE) { throw 'demo failed' }
~~~

При повторении сверяйте HEAD с испытанными SHA. Ветка может продвинуться.

- Product `0c9f46dd5c3b1d38aa3100db58b9b0701a32720e`
- Research `a47cd4fab5246862066968e25e2f0fc6d69a6b8b`

## Независимые проверки

Установщик завершился за 82,508 с. Проверка через importlib.metadata с изоляцией Python и zipfile подтвердила расположение пакета в новой среде и побайтное совпадение 228 файлов wheel за пределами dist-info. SHA-256 wheel SDK 0.4.0rc12 совпал с квитанцией установки и равен `6c78edbb145e28eb8cf844d0a6034be03e6f6a3e7412fb5683ad80eb8d56f178`.

Отдельный HTTP-клиент проверил GET /api/v2/programs с параметрами organization и year по списку DEMO из data/prepare.py. Для spb за 2025 год ожидалась пустая выборка, за 2026 год одна программа. Для nn за 2025 и 2026 годы ожидались разные пары. Для rudn и bm за 2026 год ожидалось по одной программе. Все шесть списков совпали по ID, HTTP 200, X-DB-Mode равен db2, X-Release-ID совпал с непустым release_id в теле. Индивидуальные ответы перечислены в independent.json.

## Результат PASS

Обе команды завершились с кодом 0 с первой попытки. Правок в установщик, инструкции или приложение не потребовалось. HEAD совпали с ls-remote и обеими квитанциями. fsck прошёл в обоих клонах, git status --porcelain был пуст до и после проверки. Использовались PowerShell 7.7.0 и Git 2.45.1.windows.1. Установлена миграция 0039_taxonomy_guard.

Демо заняло около 249 секунд. В исходной выдаче было восемь карточек. После публикации для nn-rpis-2025 координата «Титул, D27:D30» сменилась на «План!A62:CY72». После снятия nn-rpis-2024 осталось семь карточек. Каждая из четырёх проверок отзыва повторена 120 раз. Измерено 840 запросов без ошибок. В independent.json значение latency_ms содержит пары p95 и p99. Шесть дополнительных запросов фильтров в эти 840 не включены, поэтому замеры отражают условия совместной работы на стенде.

Браузер зафиксировал 22 проверки абитуриента, 37 проверок в сценарии редактора и восемь после изменения. При повторной поставке и восстановлении сверены 217 таблиц. После восстановления запросы о местах дали шесть ответов и 13 ожидаемых отказов. После отзыва проверка выпуска вернула 503 и новый PDF не скачался. К завершению порты 4181 и 8181 свободны, временный каталог кластера удалён. Среди доступных командных строк процессов Python, Node.js и PostgreSQL не осталось команд с полным путём этой установки.

Контрольные суммы квитанций установки, запуска и операций, версии, время UTC и результаты проверок приведены в independent.json. В документ не включены исходные журналы и рабочие каталоги.
