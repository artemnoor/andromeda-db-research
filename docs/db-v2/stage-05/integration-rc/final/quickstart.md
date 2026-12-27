# Запуск и проверка RC15 · Windows, PowerShell 7

Полный [регламент Product](https://github.com/artemnoor/andromeda/blob/63b74be465ee54713b29efa3b8408939df0889dd/backend/db_v2/INTEGRATION.ru.md) описывает редактор, роли и условия возврата. Ниже команды для новых локальных экземпляров. Все каталоги результатов должны быть новыми. Содержимое рабочих каталогов, архивы и тестовые ключи храните вне Git. Понадобятся Git, Python 3.11, uv 0.11.28, Node 22.13, npm 10 и PostgreSQL 16.12 с ICU, утилитами клиента и сервера в PATH. Внешняя служба PostgreSQL не нужна. Используйте обычную учётную запись и короткий путь без пробелов.

## Установка из чистого каталога

~~~powershell
$branch = 'codex/db2-integration-rc'
git clone --branch $branch https://github.com/artemnoor/andromeda.git product
git clone --branch $branch https://github.com/artemnoor/andromeda-db-research.git research
$p = (Resolve-Path product).Path
$r = (Resolve-Path research).Path
$rc = "$r/docs/db-v2/stage-05/integration-rc"
git -C $p switch --detach 63b74be465ee54713b29efa3b8408939df0889dd
git -C $r switch --detach 437d5d35ad2c0f0640fe3e558949237b89fb9794
$work = Join-Path $env:LOCALAPPDATA ('AndromedaRC-' + [guid]::NewGuid().ToString('N').Substring(0,8))
$env:ANDROMEDA_DB2_PG_BIN = Split-Path (Get-Command postgres.exe).Source
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
python "$p/backend/db_v2/install_lab.py" --research $r --out "$work/setup"
$py = "$p/backend/.venv/Scripts/python.exe"
$db = 'andromeda_db2.sandbox'
$lab = "$work/demo"
~~~

Обе испытанные ревизии закреплены. Чтобы проверить более поздний отчётный коммит, оставьте Research на опубликованной ветке, выполните следующую сверку на чистых клонах и убедитесь в результате PASS. Для запуска из той же пары, что и H17, затем вернитесь к закреплённому Research и используйте свежий каталог установки.

~~~powershell
git -C $r switch $branch
& $py -B "$rc/validation/verify_inputs.py" --product $p --research $r --tested-product 63b74be465ee54713b29efa3b8408939df0889dd --tested-research 437d5d35ad2c0f0640fe3e558949237b89fb9794
git -C $r switch --detach 437d5d35ad2c0f0640fe3e558949237b89fb9794
~~~

## Открыть локальную Андромеду

Для первого запуска достаточно файлов из Git.

~~~powershell
& $py -B -m $db --home $lab init --product $p --research $r
& $py -B -m $db --home $lab verify
& $py -B -m $db --home $lab serve --product $p --build
~~~

Откройте [каталог](http://127.0.0.1:4181/programs). Остановка сервера через Ctrl+C. Для остановки кластера выполните `& $py -B -m $db --home $lab stop`. Для следующего запуска того же кластера используйте `start`, затем `serve`. После истечения тестовых сессий примените `rotate` к запущенному кластеру и перезапустите приложение. Команда `init` нужна только для новой базы.

Для 40 карточек остановите предыдущий сервер, подготовьте [разрешённые оригиналы](../data/README.md) в каталогах `corpus/raw` и `corpus/holdout` и выполните команды ниже. Это вариант, использованный для локальной демонстрации.

~~~powershell
$corpus = (Resolve-Path corpus).Path
$lab = "$work/full"
& $py -B -m $db --home $lab init --product $p --research $r --raw "$corpus/raw" --holdout "$corpus/holdout"
& $py -B -m $db --home $lab verify
& $py -B -m $db --home $lab serve --product $p --build
~~~

## Повторить проверки

Освободите порты 4181 и 8181. Воспроизведение demo, каталога и двух обновлений запускает временные экземпляры. При любом ненулевом коде выхода остановите последовательность и изучите журнал соответствующего шага. При успехе изучите также статус в каждом `run.json`. Для первого шага корпус не требуется.

~~~powershell
$run = @('-B', "$rc/accept.py", '--product', $p, '--setup', "$work/setup")
& $py @run --step demo --out "$work/first"
$corpus = (Resolve-Path corpus).Path
& $py @run --corpus $corpus --groups 2 --step full --out "$work/catalog"
& $py @run --corpus $corpus --groups 2 --step upgrade --step pitr --out "$work/upgrade"
Push-Location $p
try { & $py -B "$rc/profile_attribution/check.py" } finally { Pop-Location }
~~~

Для полного цикла нужны дополнительные [наборы данных и условия](../README.md). Эта команда приведена для воспроизведения исходного задания. Длинный цикл H17 не выполнялся.

~~~powershell
$inputRoot = (Resolve-Path inputs).Path
$snapshots = @('--corpus', $corpus, '--adm7', "$inputRoot/adm7", '--adm10', "$inputRoot/adm10",
              '--documents', "$inputRoot/documents", '--museum', "$inputRoot/museum.html",
              '--etu', "$inputRoot/etu", '--tver', "$inputRoot/tver")
& $py @run @snapshots --step all --out "$work/all"
~~~

## Архив и восстановление

Остановите приложение и запись в исходную базу. Для проверки используйте собственный доверенный архив с файлом SHA-256 рядом, независимый новый каталог восстановления и соответствующий архиву источник. Сохранённые ссылки закрыты до сверки. Если исходная база недоступна, не открывайте их вручную. После точки архива понадобится повторно поставить более поздние изменения.

~~~powershell
& $py -B -m $db --home $lab backup --archive "$work/demo.dump"
& $py -B -m $db --home "$work/recovered" restore --archive "$work/demo.dump"
$restored = (& $py -B -m $db --home "$work/recovered" verify | ConvertFrom-Json)
if ($restored.status.profile_links_sealed) {
    & $py -B -m $db --home $lab start
    & $py -B -m $db --home "$work/recovered" reconcile-results --source-home $lab
}
& $py -B -m $db --home "$work/recovered" verify
& $py -B -m $db --home "$work/recovered" stop
~~~

## Откат редакторской правки

Перед публикацией запишите UUID выпуска. Для отката пояснения ННГУ после редакторского сценария в [регламенте](https://github.com/artemnoor/andromeda/blob/63b74be465ee54713b29efa3b8408939df0889dd/backend/db_v2/INTEGRATION.ru.md) введите его в следующем блоке. Операция создаёт новый выпуск и сохраняет историю. При повторе запроса оставьте те же параметры и идентификатор команды. Снятые программы остаются снятыми.

~~~powershell
$before = [guid](Read-Host 'UUID выпуска до правки')
$expected = (& $py -B -m $db --home $lab status | ConvertFrom-Json).release_id
$command = [guid]::NewGuid()
& $py -B -m $db --home $lab rollback --program nn-rpis-2025 --expected $expected --from-release $before --command-id $command
& $py -B -m $db --home $lab verify
& $py -B -m $db --home $lab stop
~~~

Возврат к прежнему режиму приложения выполняется в отдельной изолированной среде без параметров DB 2.0. Для проверки отката схемы используйте `--step upgrade` с архивом предыдущей версии в одноразовых кластерах. Эти инструкции не переключают рабочие базы.
