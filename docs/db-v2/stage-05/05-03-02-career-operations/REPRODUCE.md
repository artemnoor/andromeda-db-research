# Воспроизведение Stage 05.3.2

Исполняемый коммит `48e7db2902a242f35fd68021f42cd7ef31f40852` проверен из чистого локального клона. Основание `c90e2b18522ce9a78a59320b34b2d1746bf6f440`, отчёт предыдущей приёмки `01111e765786c91560e3074fa3350ca3a573ade0`. Product `2ce3966f9b9c5c44b888082d667a570022b84d96`, установленный SDK `0.3.0.dev10`, PostgreSQL 16.12. Сохранённые снимки читаются по SHA из прежних реестров.

```powershell
$env:PYTHONUTF8 = '1'
$env:ANDROMEDA_DB2_PG_BIN = '<PostgreSQL 16.12 bin>'
$env:CURRICULUM_RAW = $raw
Set-Location "$research/docs/db-v2/stage-05/05-03-01-curriculum-careers"
& $py -m pytest -q -p no:cacheprovider --junitxml="$out/research.xml"
& $py -O verify.py --raw $raw --out $out
& $py -O impact.py --raw $raw --new-raw $new --out "$out/impact-current.json"
& $py -O sdk_lab.py --raw $raw --new-raw $new --product $product --control --stress --out "$out/sdk.json"
& $py -O sdk_lab.py --raw $raw --new-raw $new --product $product --inputs tusur-pe-2023 --out "$out/tusur-only.json"
```

Переменные `$research` и `$product` указывают на клоны Research и Product. `$py` — Python из окружения с установленным dev10 и зависимостями 05.3.1-R. `$raw` и `$new` — соответственно прежние снимки и комплект ТУСУРа. `$out` — отдельная папка вывода. Стенд создаёт временный PostgreSQL и SQLite с каталогом в одном временном корне. Для повтора с закреплёнными снимками, установленным wheel и локальными клонами сеть не нужна.

В `sdk.json` проверить `revoked_live_gate`, `stress`, `stored_projection` и `current_projection`. Сопоставлять хеши выпуска и наборы пар. UUID, моменты фиксации и измеренное время принадлежат конкретному запуску.

Для поимённой и семантической сверки `$accepted` указывает на папку `remediation/results` из опубликованного отчёта 05.3.1-R. Используйте её без изменений.

```powershell
& $py ../05-03-02-career-operations/check_results.py --results $out --accepted-results $accepted --out "$out/verification.json"
```
