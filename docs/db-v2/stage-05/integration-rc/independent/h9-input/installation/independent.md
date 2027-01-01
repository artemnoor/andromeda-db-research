# H9 · Независимая установка и демо

**PASS** за одну попытку. Независимый агент прошёл установку по Product `backend/db_v2/INTEGRATION.ru.md` и автоматическую проверку по Research `docs/db-v2/stage-05/integration-rc/README.md`. Команд хватило без исправлений исходников или ручной подготовки БД. Два полных клона и новые среды созданы на общей машине с доступными кэшами инструментов. По заданию отключено преобразование строк при клонировании, выбран новый короткий рабочий каталог и отдельный каталог результатов. Вариант с настройками Git по умолчанию, ручной запуск serve, полный корпус и эксплуатационный допуск этим опытом не проверялись.

Перед установкой и после демо HEAD и git ls-remote совпали. Оба дерева чистые, без shallow, promisor и alternates. git fsck --full завершился с кодом 0 без сообщений для каждого клона в обоих проходах.

- Product `ff622afbde15aae7a487615293b9d7473b014064`
- Research `61d4d83d740809c808930e74c3b9b6f66f6898ba`
- SDK 0.4.0rc10 загружен из site-packages. Обе сборки wheel дали SHA-256 `986ef00dccb9519d55034c597c31343d83bec2585f28b5b87ebc494871bb00bf`. Файл дополнительно сверен по хешу.
- PostgreSQL 16.12, миграция `0036_receipt_contract`. Установка заняла 71.45 с, демо 232.01 с.

Демо загрузило 8 карточек. На 840 уникальных HTTP-запросов пришлось 0 ошибок. Пять браузерных прогонов включая восстановление выполнили 69 проверок без ошибок страниц и запрещённых обращений. В карточке nn-rpis-2025 после редакторской правки указатель «Титул, D27:D30» сменился на «План!A63:CY71». Повторная поставка и восстановление проверили по 217 таблиц. После завершения порты 8181 и 4181 свободны, наблюдавшиеся процессы PostgreSQL завершены, временный каталог удалён. Контрольные суммы локальных протоколов и сводка сохранены в independent.json.

## Повторение в пустой папке с PostgreSQL 16.12 в PATH

~~~powershell
$branch = 'codex/db2-integration-rc'
git -c core.autocrlf=false clone --branch $branch https://github.com/artemnoor/andromeda.git product
git -c core.autocrlf=false clone --branch $branch https://github.com/artemnoor/andromeda-db-research.git research
$p = (Resolve-Path product).Path
$r = (Resolve-Path research).Path
$rc = "$r/docs/db-v2/stage-05/integration-rc"
$work = $PWD.Path
$env:ANDROMEDA_DB2_PG_BIN = Split-Path (Get-Command postgres.exe).Source
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
python "$p/backend/db_v2/install_lab.py" --research $r --out "$work/setup"
$py = "$p/backend/.venv/Scripts/python.exe"
$run = @('-B', "$rc/accept.py", '--product', $p, '--setup', "$work/setup")
& $py @run --step demo --out "$work/results/demo"
~~~
