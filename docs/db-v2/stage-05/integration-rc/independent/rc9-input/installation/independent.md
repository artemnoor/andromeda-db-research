# Независимый запуск H7 · PASS

Отдельный агент проверки установил два полных клона из GitHub на общей машине Windows в новом каталоге. Установка и автоматическая команда demo выполнены в PowerShell 7.7.0 с Python 3.11.9, PostgreSQL 16.12 в PATH и отдельным временным каталогом. Допуск владельца, ручное тестирование людьми, полный корпус и команда all выходят за пределы этого прогона.

## Установка

2026-12-27T05:45:58.1769080+03:00 — 2026-12-27T05:47:12.4316859+03:00, код 0. В обоих клонах до и после демо HEAD совпал с ls-remote ветки codex/db2-integration-rc. Проверены origin, полный клон без alternates, чистота дерева и git fsck --full --strict.

- Product `8545499edd51b33a2c0a8ee8d2ef965503191d97`
- Research `0dd6f243e13f9b66bb4f2c7fbd9431ad8012468a`
- SDK `0.4.0rc8`, две совпавшие сборки wheel. SHA-256 `41d6b9cbba8077a41acd33e98a231df945d0d43c99e6fe1488c2bd831e35674f`

## Приложение

2026-12-27T05:47:24.1642550+03:00 — 2026-12-27T05:51:09.1234997+03:00, код 0. Миграция `0034_integrity` проверена дважды. На восьми карточках выполнено 69 проверок Chromium в пяти сценариях с FastAPI и собранным frontend. Ошибок страницы и запрещённых запросов нет. Пройдены быстрые смены фильтров, сравнение, выбор дисциплин, редактура, чтение истории и отзыв. У nn-rpis-2025 координата источника изменилась с `Титул, D27:D30` на `План!A63:CY71`, план сохранился. При остановке PostgreSQL три GET и один POST вернули 503. После перезапуска приложение восстановило соединения. Повторная поставка не изменила содержимое таблиц. Выполнено 840 уникальных HTTP-запросов в измеряемой серии.

## Восстановление

В новом кластере сверены 217 таблиц с квитанциями, прежнее и новое чтения, результат браузера. До подтверждения ответов прошло 20.925 с. Старая сессия отклонена. Одна контрольная операция после резервной копии отсутствовала при восстановлении. Повторный откат занял 0.250 с и вернул исходное содержание с новым выпуском. Время измерено на локальном демо, цели RPO и RTO владелец здесь не утверждал.

## Повторение

Рабочий каталог и его подкаталог tmp-install подготовлены до запуска. Переменная PATH включает bin PostgreSQL только для процесса. Показаны команды без перенаправления журналов.

~~~powershell
$branch = 'codex/db2-integration-rc'
git clone -q --branch $branch https://github.com/artemnoor/andromeda.git product
git clone -q --branch $branch https://github.com/artemnoor/andromeda-db-research.git research
$work = (Get-Location).Path
$env:TEMP=$env:TMP="$work/tmp-install"
$p=(Resolve-Path product).Path
$r=(Resolve-Path research).Path
$rc="$r/docs/db-v2/stage-05/integration-rc"
$env:ANDROMEDA_DB2_PG_BIN=Split-Path (Get-Command postgres.exe).Source
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
python "$p/backend/db_v2/install_lab.py" --research $r --out "$work/setup"
$py="$p/backend/.venv/Scripts/python.exe"
$run=@('-B',"$rc/accept.py",'--product',$p,'--setup',"$work/setup")
& $py @run --step demo --out "$work/results/demo"
~~~

## SHA-256

- `setup/distribution/andromeda_db2-0.4.0rc8-py3-none-any.whl` — `41d6b9cbba8077a41acd33e98a231df945d0d43c99e6fe1488c2bd831e35674f`
- `setup/installation.json` — `2e3ad1d4bce73feef2e981576aaafeef4fd81911edecc20620363e892e96e5a1`
- `results/demo/run.json` — `c6532d95c98761ed2e59d823fec2a6f4a2c933deffb72beaa2358237d4031307`
- `results/demo/demo/after.json` — `24d34dfbe13d9dbc11c4c4dfd7196c8d21ead37c9f91509a1fd92bf4245e1c39`
- `results/demo/demo/applicant.json` — `0a1bbafabfc315f65f45f5e1f537fd41faaced0296ddca37e9b3a49ff574fd68`
- `results/demo/demo/editor.json` — `f01ad0e6ee407672ced0963356399cd54f4d8a734c16c90450db69ab791ae485`
- `results/demo/demo/operations.json` — `45c4576a1305d96eaacbcdf84d12a61bf5f87159ff4479db3be33df37e52b13e`
- `results/demo/demo/restored.json` — `9b0b86f378735c0251f1990fb13cdd5f10170dc24ac25bf9a51b40882b6d9190`
- `results/demo/demo/sources.json` — `a5c5aac3bc8c6150c040b7b2d46d4f8400c96a99e9d57ba69db137ea16217df6`
- `results/demo/demo/table-hashes.json` — `953dfd488f22f84b6fa3cd2527db2ac824ba75c86f569de6d2a2cdc7bf2f71ce`
