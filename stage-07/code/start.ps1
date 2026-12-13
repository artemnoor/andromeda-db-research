$ErrorActionPreference='Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$base=(Resolve-Path '..\Andromeda-Stage4').Path
if (!(Test-Path lab\db)) {
 if (Test-Path "$base\db\postmaster.pid") {throw 'Stop the source cluster before copying'}
 if (Get-ChildItem "$base\db\pg_tblspc") {throw 'Unexpected tablespaces'}
 Copy-Item -LiteralPath "$base\db" -Destination lab\db -Recurse
 Add-Content lab\db\postgresql.conf -Value @('','port=56247',"cluster_name='andromeda_stage7'",'') -Encoding ascii
}
if (!(Test-Path lab\db\postmaster.pid)) {
 pg_ctl -D lab\db -p "$base\pg\bin\postgres.exe" -l lab\pg16.log start
 if ($LASTEXITCODE) {throw 'Cannot start local copy'}
}
if ((psql -XAt -d postgres -c "show cluster_name") -ne 'andromeda_stage7') {throw 'Wrong cluster'}
psql -XAt -d heavy -c "select version(),count(*) from curriculum_items"
