# Чистый повтор Stage 05.3.1-R

Исполняемый Research — `c90e2b18522ce9a78a59320b34b2d1746bf6f440`, дерево `54e934284130e95b7479f9fa963e8d41be1451e2`. Product — `2ce3966f9b9c5c44b888082d667a570022b84d96`, дерево `ef0e8b4a2bb3588e439d13d131e818257e7d3b74`. Ветка отчёта содержит последующие документы проверки. Выполнять команды в собственной временной папке. Оригинальные PDF и XLSX хранятся вне репозитория.

```powershell
git -c core.autocrlf=false clone --single-branch -b codex/stage-05-3-1-remediation https://github.com/artemnoor/andromeda-db-research.git research
git -c core.autocrlf=false clone --single-branch -b codex/stage-05-2-final https://github.com/artemnoor/andromeda.git product
git -C research switch --detach c90e2b18522ce9a78a59320b34b2d1746bf6f440
git -C product switch --detach 2ce3966f9b9c5c44b888082d667a570022b84d96
git -C research status --porcelain
git -C product status --porcelain
git -C research ls-remote origin refs/heads/codex/stage-05-3-1-remediation
git -C product ls-remote origin refs/heads/codex/stage-05-2-final
$research = (Resolve-Path research).Path
$product = (Resolve-Path product).Path
$stage = Join-Path $research 'docs/db-v2/stage-05/05-03-01-curriculum-careers'
$raw = (Resolve-Path './snapshots/original').Path
$new = (Resolve-Path './snapshots/tusur').Path
$out = (New-Item -ItemType Directory './results').FullName
python -m venv lab-env
$py = (Resolve-Path lab-env/Scripts/python.exe).Path
& $py -m pip wheel --no-deps "$product/backend/db_v2" -w wheel
$sdk = (Get-ChildItem 'wheel/andromeda_db2-0.3.0.dev10-*.whl').FullName
& $py -m pip install $sdk 'requests==2.34.2' 'openpyxl==3.1.5' 'PyMuPDF==1.25.1' 'pytest==9.2.0'
Get-FileHash $sdk -Algorithm SHA256
$env:PYTHONUTF8 = '1'
$env:CURRICULUM_RAW = $raw
$env:ANDROMEDA_DB2_PG_BIN = '<PostgreSQL 16.12 bin>'
Push-Location "$product/backend/db_v2"
$tests = Get-ChildItem tests -File | Where-Object { $_.Name -match '^test_(0513|sdk|m6_provenance_publication|remediation_publication)' } | Select-Object -ExpandProperty FullName
& $py -m pytest -p no:cacheprovider -q @tests --junitxml="$out/product.xml"
Pop-Location
Set-Location $stage
& $py -m pytest -p no:cacheprovider -q --junitxml="$out/research.xml"
& $py -O verify.py --raw $raw --out $out
& $py -O historical.py $product "$out/historical.json"
& $py -O sdk_lab.py --raw $raw --new-raw $new --product $product --control --stress --out "$out/sdk.json"
& $py remediation/r4_independent.py --research $research --product $product --raw $raw --output "$out/r4-independent.json"
& $py remediation/recheck.py --research $research --raw $raw --new-raw $new --out $out
```

Команда `recheck.py` принимает пару исходных JUnit XML `--original-product-xml`, `--original-research-xml` и пару новых `--product-xml`, `--research-xml`. Состав и исходы сравниваются по имени модуля и теста. Опубликованный [поимённый список](results/test-identities.json) пригоден для проверки и без исходного файла аудита.

Для проверки одного плана передать запись источника из `holdout-sources.json` в отдельном JSON. Оракулы `tusur-first-oracle.json`, `tusur-second-oracle.json`, `tusur-third-oracle.json`, `tusur-fourth-oracle.json` соответствуют 1723, 1441, 1344 и 1727.

```powershell
$docs = Get-Content remediation/holdout-sources.json -Raw | ConvertFrom-Json
$phases = @{'tusur-pe-2023'='first'; 'tusur-pe-2021'='second'; 'tusur-pe-2020'='third'; 'tusur-econ-2023'='fourth'}
foreach ($id in $phases.Keys) {
  $doc = $docs | Where-Object id -eq $id
  $phase = $phases[$id]
  $doc | ConvertTo-Json -Depth 10 | Set-Content "$out/$id-source.json" -Encoding utf8NoBOM
  & $py remediation/holdout_check.py --pdf "$new/$id.pdf" --doc "$out/$id-source.json" --oracle "remediation/tusur-$phase-oracle.json" --out "$out/tusur-$phase.json"
  if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
```

Кэш оригиналов формируется по реестрам `data/sources.json`, `data/additional-sources.json`, `data/control-sources.json`, `data/extra-check-source.json` и `remediation/holdout-sources.json`. `lab.py --fetch` и `fresh_check.py --fetch` загружают по ссылке и сверяют ожидаемый SHA-256. Изменившиеся байты требуют новой записи об источнике. Проверки с закреплёнными исходниками, заранее собранным wheel и доступными Git-объектами проходят без сети.

PostgreSQL 16.12 работает на loopback со случайным портом и миграцией `0023_adm_disclosure`. `--stress` проверяет снимки всех прикладных таблиц, останавливает и поднимает тот же лабораторный кластер и делает полные повторы через разные подключения. Исходный журнал Product и журнал адаптера проверяются отдельно. UUID, моменты регистрации, WAL и длительности меняются между кластерами. Идентификаторы и квитанции совпадают при повторе в одном кластере. Семантические хеши расчётов сопоставляются между кластерами.

Стенд приёмки — Windows 10 19045, Python 3.11.9, AMD Ryzen 5 5600X, 15,92 ГиБ RAM. SHA-256 собранного wheel `4c5dd01f234e37269a472ac21833c1f058d5c2157591bade5ef8cec2766ba146`. SHA архива может зависеть от сборщика и временных меток. Связь со стендом задают исходный коммит, версия установленных зависимостей и разрешение импорта SDK вне Product checkout.
