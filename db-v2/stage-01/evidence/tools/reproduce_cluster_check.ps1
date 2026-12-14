# Safe local cluster start/readiness/read-only-check/stop reproduction.
# Paths are provided via environment variables; no local paths/secrets are embedded.
# Does not touch production or modify data.
param(
  [string]$EvidenceDir = (Join-Path $PSScriptRoot '..\cluster-runs'),
  [string]$PgBin = $(if ($env:PGBIN) { $env:PGBIN } else { 'C:\Program Files\PostgreSQL\17\bin' })
)
$ErrorActionPreference = 'Stop'
$localCluster = $env:AUDIT_LOCAL_CLUSTER_DIR
$tempCluster = $env:AUDIT_TEMP_CLUSTER_DIR
New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null
$logPath = Join-Path $EvidenceDir ("successful-rerun-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + ".log")

function Log([string]$text) {
  $line = "[{0}] {1}" -f (Get-Date -Format o), $text
  Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
  Write-Host $line
}

function Wait-Ready([int]$port, [int]$attempts = 30) {
  for ($i = 0; $i -lt $attempts; $i++) {
    & "$PgBin\pg_isready.exe" -h 127.0.0.1 -p $port -t 2 *> $null
    if ($LASTEXITCODE -eq 0) { return $true }
    Start-Sleep -Milliseconds 500
  }
  return $false
}

function Run-Cluster([string]$label, [string]$clusterDir, [string]$logFile, [int]$port, [string]$psqlUser, [string]$psqlDb, [string]$query) {
  Log "=== $label ==="
  if (-not $clusterDir -or -not (Test-Path (Join-Path $clusterDir 'PG_VERSION'))) {
    Log "SKIP: cluster directory is not configured/found"
    return 2
  }
  if (-not $logFile) { $logFile = Join-Path $EvidenceDir "postgres-port$port.log" }
  & "$PgBin\pg_isready.exe" -h 127.0.0.1 -p $port -t 2 *> $null
  if ($LASTEXITCODE -ne 0) {
    Log "starting PostgreSQL cluster on 127.0.0.1:$port"
    $argLine = "-D `"$clusterDir`" -l `"$logFile`" -o `"-h 127.0.0.1 -p $port`" start"
    $proc = Start-Process -FilePath "$PgBin\pg_ctl.exe" -ArgumentList $argLine -WindowStyle Hidden -PassThru
    Log "pg_ctl start launcher pid=$($proc.Id)"
  } else {
    Log "cluster already running on port $port"
  }
  $ready = Wait-Ready $port
  Log "pg_isready=$ready"
  if (-not $ready) { return 1 }
  Log "read-only SELECT: $query"
  $result = & "$PgBin\psql.exe" -w -h 127.0.0.1 -p $port -U $psqlUser -d $psqlDb -At -F '|' -c "SET default_transaction_read_only = on; $query" 2>&1
  $rc = $LASTEXITCODE
  Log ("psql exit=$rc output=" + (($result | Out-String).Trim()))
  Log "stopping cluster (pg_ctl stop -m fast)"
  $stopArg = "-D `"$clusterDir`" stop -m fast"
  $stopProc = Start-Process -FilePath "$PgBin\pg_ctl.exe" -ArgumentList $stopArg -WindowStyle Hidden -Wait -PassThru
  Log ("pg_ctl stop exit=$($stopProc.ExitCode)")
  if ($rc -ne 0) { return $rc }
  if ($stopProc.ExitCode -ne 0) { return $stopProc.ExitCode }
  return 0
}

$q = "select current_database(), current_user, current_setting('server_version'); select version_num from academic_data_alembic_version; select count(*) from information_schema.tables where table_schema='public' and table_type='BASE TABLE';"
$rc1 = Run-Cluster 'local safe copy academic_data_2026_dev (PG 17.4)' $localCluster '' 55432 'reader' 'academic_data_2026_dev' $q
$rc2 = Run-Cluster 'temporary head schema probe audit_schema_dev (PG 17.4)' $tempCluster '' 55435 'postgres' 'audit_schema_dev' $q
Log "FINAL_EXIT local=$rc1 temp=$rc2"
if ($rc1 -eq 2 -and $rc2 -eq 2) { Log 'No clusters configured (set AUDIT_LOCAL_CLUSTER_DIR / AUDIT_TEMP_CLUSTER_DIR).'; exit 0 }
if ($rc1 -ne 0 -or $rc2 -ne 0) { exit 1 }
