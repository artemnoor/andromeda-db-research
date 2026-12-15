#requires -Version 5.1
<#
Safe reproduction of local PostgreSQL cluster checks for Stage 01.

Design:
  * Statuses: PASS / FAIL / SKIP / BLOCKED (never treats missing clusters as PASS).
  * Starts only clusters configured by the caller; stops ONLY clusters started by this script
    (tracked in a finally block, including after exceptions/interrupts).
  * Verifies: port readiness, PostgreSQL major version, instance identity (system identifier),
    expected database, Alembic revision, public base-table count and required objects.
  * Detailed logs + JSON summary in -EvidenceDir.
  * No production access; no data modifications (read-only SELECT + psql default_transaction_read_only).

Exit codes: 0 = PASS, 1 = FAIL, 2 = SKIP, 3 = BLOCKED, 4 = usage/configuration error.

Required environment/parameters:
  AUDIT_LOCAL_CLUSTER_DIR / -LocalClusterDir   (or -ConfigPath JSON)
  AUDIT_TEMP_CLUSTER_DIR  / -TempClusterDir    (optional; if unset that cluster -> SKIP)
  PGBIN / -PgBin                                  (PostgreSQL bin directory)
  Expected values via parameters or env (see below).
#>
[CmdletBinding()]
param(
  [string]$EvidenceDir = (Join-Path $PSScriptRoot '..\cluster-runs'),
  [string]$PgBin = $(if ($env:PGBIN) { $env:PGBIN } else { '' }),
  [string]$LocalClusterDir = $env:AUDIT_LOCAL_CLUSTER_DIR,
  [string]$TempClusterDir = $env:AUDIT_TEMP_CLUSTER_DIR,
  [int]$LocalPort = $(if ($env:AUDIT_LOCAL_PORT) { [int]$env:AUDIT_LOCAL_PORT } else { 55432 }),
  [int]$TempPort = $(if ($env:AUDIT_TEMP_PORT) { [int]$env:AUDIT_TEMP_PORT } else { 55435 }),
  [string]$LocalDatabase = $(if ($env:AUDIT_LOCAL_DB) { $env:AUDIT_LOCAL_DB } else { 'academic_data_2026_dev' }),
  [string]$TempDatabase = $(if ($env:AUDIT_TEMP_DB) { $env:AUDIT_TEMP_DB } else { 'audit_schema_dev' }),
  [string]$LocalUser = $(if ($env:AUDIT_LOCAL_USER) { $env:AUDIT_LOCAL_USER } else { 'reader' }),
  [string]$TempUser = $(if ($env:AUDIT_TEMP_USER) { $env:AUDIT_TEMP_USER } else { 'postgres' }),
  [string]$ExpectedPgMajor = $(if ($env:AUDIT_EXPECTED_PG_MAJOR) { $env:AUDIT_EXPECTED_PG_MAJOR } else { '16' }),
  [string]$ExpectedLocalRevision = $(if ($env:AUDIT_LOCAL_REVISION) { $env:AUDIT_LOCAL_REVISION } else { 'de41afbb52c8' }),
  [string]$ExpectedTempRevision = $(if ($env:AUDIT_TEMP_REVISION) { $env:AUDIT_TEMP_REVISION } else { 'a419d3e81b7c' }),
  [int]$ExpectedLocalTables = $(if ($env:AUDIT_LOCAL_TABLES) { [int]$env:AUDIT_LOCAL_TABLES } else { 76 }),
  [int]$ExpectedTempTables = $(if ($env:AUDIT_TEMP_TABLES) { [int]$env:AUDIT_TEMP_TABLES } else { 82 }),
  [string]$ExpectedLocalIdentity = $env:AUDIT_LOCAL_SYSTEM_ID,
  [string]$ExpectedTempIdentity = $env:AUDIT_TEMP_SYSTEM_ID,
  [string]$ExpectedLocalObjects = $(if ($env:AUDIT_LOCAL_REQUIRED_TABLES) { $env:AUDIT_LOCAL_REQUIRED_TABLES } else { 'data_releases,active_data_release,academic_data_alembic_version' }),
  [string]$ExpectedTempObjects = $(if ($env:AUDIT_TEMP_REQUIRED_TABLES) { $env:AUDIT_TEMP_REQUIRED_TABLES } else { 'data_releases,active_data_release,academic_data_alembic_version,prof_test_saved_results' }),
  [int]$StartTimeoutSeconds = 45,
  [switch]$SimulateExceptionAfterStart
)

$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$logPath = Join-Path $EvidenceDir ("cluster-check-" + $stamp + ".log")
$jsonPath = Join-Path $EvidenceDir ("cluster-check-" + $stamp + ".json")
$script:logLines = New-Object System.Collections.Generic.List[string]
$script:results = New-Object System.Collections.Generic.List[object]
$script:started = New-Object System.Collections.Generic.List[object]
$script:launchAttempted = @{}

function Log([string]$text) {
  $line = "[{0}] {1}" -f (Get-Date -Format o), $text
  $script:logLines.Add($line)
  Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
  Write-Host $line
}

function Find-PgBin {
  param([string]$Requested)
  if ($Requested) {
    if (Test-Path (Join-Path $Requested 'pg_ctl.exe')) { return $Requested }
    return $null
  }
  $cmd = Get-Command pg_ctl.exe -ErrorAction SilentlyContinue
  if ($cmd) { return (Split-Path $cmd.Source -Parent) }
  $candidates = @()
  if (Test-Path 'C:\Program Files\PostgreSQL') {
    $candidates = Get-ChildItem 'C:\Program Files\PostgreSQL' -Directory -ErrorAction SilentlyContinue |
      Sort-Object { [int]($_.Name -replace '\D','') } -Descending |
      ForEach-Object { Join-Path $_.FullName 'bin' }
  }
  foreach ($c in $candidates) { if (Test-Path (Join-Path $c 'pg_ctl.exe')) { return $c } }
  return $null
}

function Get-ControlDataIdentity {
  param([string]$Bin, [string]$DataDir)
  try {
    $out = & (Join-Path $Bin 'pg_controldata.exe') $DataDir 2>$null | Out-String
    $m = [regex]::Match($out, 'Database system identifier:\s*(\d+)')
    if ($m.Success) { return $m.Groups[1].Value }
  } catch { }
  return $null
}

function Invoke-Psql {
  param([string]$Bin, [int]$Port, [string]$User, [string]$Database, [string]$Sql, [int]$TimeoutSec = 15)
  $psql = Join-Path $Bin 'psql.exe'
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $psql
  $psi.Arguments = "-w -X -q -A -t -v ON_ERROR_STOP=1 -h 127.0.0.1 -p $Port -U `"$User`" -d `"$Database`" -c `"$($Sql.Replace('"','\"'))`""
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.CreateNoWindow = $true
  $p = New-Object System.Diagnostics.Process
  $p.StartInfo = $psi
  $p.Start() | Out-Null
  if (-not $p.WaitForExit($TimeoutSec * 1000)) { try { $p.Kill() } catch {}; return @{ ok=$false; out=''; err='timeout'; code=124 } }
  $out = $p.StandardOutput.ReadToEnd().Trim()
  $err = $p.StandardError.ReadToEnd().Trim()
  return @{ ok=($p.ExitCode -eq 0); out=$out; err=$err; code=$p.ExitCode }
}

function Invoke-PgCtl {
  param([string]$Bin, [string[]]$Arguments, [string]$LogFile, [int]$TimeoutSec = 60)
  $exe = Join-Path $Bin 'pg_ctl.exe'
  $outFile = $LogFile + '.out.tmp'
  $errFile = $LogFile + '.err.tmp'
  $argLine = ($Arguments | ForEach-Object {
    if ($_ -match '[\s"]') { '"' + ($_ -replace '"','\"') + '"' } else { $_ }
  }) -join ' '
  $p = Start-Process -FilePath $exe -ArgumentList $argLine -WindowStyle Hidden -PassThru -RedirectStandardOutput $outFile -RedirectStandardError $errFile
  $finished = $p.WaitForExit($TimeoutSec * 1000)
  if (-not $finished) {
    try { $p.Kill() } catch {}
    $out0 = Get-Content $outFile -Raw -ErrorAction SilentlyContinue
    $err0 = Get-Content $errFile -Raw -ErrorAction SilentlyContinue
    Remove-Item $outFile,$errFile -Force -ErrorAction SilentlyContinue
    return @{ ok=$false; code=124; out=$out0; err="timeout $err0" }
  }
  $out = Get-Content $outFile -Raw -ErrorAction SilentlyContinue
  $err = Get-Content $errFile -Raw -ErrorAction SilentlyContinue
  Remove-Item $outFile,$errFile -Force -ErrorAction SilentlyContinue
  return @{ ok=$true; code=0; out=$out; err=$err }
}

function Test-PortReady {
  param([string]$Bin, [int]$Port)
  & (Join-Path $Bin 'pg_isready.exe') -h 127.0.0.1 -p $Port -t 2 *> $null
  return ($LASTEXITCODE -eq 0)
}

function Stop-StartedCluster {
  param([string]$Bin, [string]$DataDir, [int]$Port, [string]$Label)
  $ctl = Invoke-PgCtl -Bin $Bin -Arguments @('-D', $DataDir, 'stop', '-m', 'fast', '-w', '-t', '30') -LogFile (Join-Path $EvidenceDir "stop-$Label-$Port")
  Start-Sleep -Milliseconds 500
  $stillReady = Test-PortReady -Bin $Bin -Port $Port
  Log "STOP ${Label} port=$Port stop_command_ok=$($ctl.ok) still_ready=$stillReady"
  return (-not $stillReady)
}

function Test-OneCluster {
  param(
    [string]$Label,
    [string]$DataDir,
    [int]$Port,
    [string]$Database,
    [string]$User,
    [string]$ExpectedRevision,
    [int]$ExpectedTables,
    [string]$ExpectedIdentity,
    [string]$RequiredObjects
  )
  $res = [ordered]@{
    label=$Label; data_dir_configured=[bool]$DataDir; status='BLOCKED'; reason='';
    started_by_script=$false; was_running=$false; port=$Port; database=$Database;
    server_version=''; pg_major=''; expected_pg_major=$ExpectedPgMajor;
    instance_identity=''; expected_identity=$ExpectedIdentity;
    revision=''; expected_revision=$ExpectedRevision;
    public_tables=$null; expected_public_tables=$ExpectedTables;
    required_objects_ok=$false; checks=@()
  }
  if (-not $DataDir) { $res.status='SKIP'; $res.reason='cluster directory not configured'; Log "SKIP ${Label}: not configured"; return $res }
  if (-not (Test-Path (Join-Path $DataDir 'PG_VERSION'))) { $res.reason='PG_VERSION not found in cluster directory'; Log "BLOCKED ${Label}: $($res.reason)"; return $res }

  # Already running: never take ownership and never stop it.
  if (Test-PortReady -Bin $PgBin -Port $Port) {
    $res.was_running = $true
    $res.status = 'SKIP'
    $res.reason = 'port already accepting connections before script start; cluster is not owned by this script and will not be stopped'
    Log "SKIP ${Label}: $($res.reason) (port=$Port)"
    return $res
  }

  $identityBefore = Get-ControlDataIdentity -Bin $PgBin -DataDir $DataDir
  if ($ExpectedIdentity -and $identityBefore -and $identityBefore -ne $ExpectedIdentity) {
    $res.status = 'FAIL'
    $res.reason = "instance identity mismatch before start: expected $ExpectedIdentity, got $identityBefore"
    Log "FAIL ${Label}: $($res.reason)"
    return $res
  }
  $serverLog = Join-Path $EvidenceDir ("postgres-$Label-$Port.log")
  $script:launchAttempted[$Label] = $true
  Log "START $Label data_dir=$DataDir port=$Port user=$User db=$Database"
  $start = Invoke-PgCtl -Bin $PgBin -Arguments @('-D', $DataDir, '-l', $serverLog, '-o', "-h 127.0.0.1 -p $Port", 'start', '-w', '-t', "$StartTimeoutSeconds") -LogFile (Join-Path $EvidenceDir "start-$Label-$Port") -TimeoutSec ($StartTimeoutSeconds + 15)
  $ready = $false
  for ($i=0; $i -lt 30; $i++) { if (Test-PortReady -Bin $PgBin -Port $Port) { $ready=$true; break }; Start-Sleep -Milliseconds 300 }
  if ($ready) {
    $script:started.Add([pscustomobject]@{Label=$Label;DataDir=$DataDir;Port=$Port}) | Out-Null
    $res.started_by_script = $true
    Log "STARTED $Label by script; tracked for cleanup"
  }
  if (-not $ready) {
    $res.status='FAIL'; $res.reason="pg_ctl start did not become ready (command_ok=$($start.ok))"
    Log "FAIL ${Label}: $($res.reason); err=$($start.err)"
    return $res
  }
  if ($SimulateExceptionAfterStart) { throw "Simulated exception after starting $Label (cleanup test)" }

  $version = Invoke-Psql -Bin $PgBin -Port $Port -User $User -Database $Database -Sql "SELECT current_setting('server_version') || '|' || current_setting('server_version_num');"
  if (-not $version.ok) { $res.status='FAIL'; $res.reason="connection/query failed: $($version.err)"; Log "FAIL ${Label}: $($res.reason)"; return $res }
  $parts = $version.out.Split('|')
  $res.server_version = $parts[0]
  if ($parts.Length -gt 1 -and $parts[1] -match '^\d+$') { $res.pg_major = [string][math]::Floor([int]$parts[1] / 10000) }
  if ($res.pg_major -ne $ExpectedPgMajor) { $res.status='FAIL'; $res.reason="PostgreSQL major mismatch: expected $ExpectedPgMajor, got $($res.pg_major) ($($res.server_version))"; Log "FAIL ${Label}: $($res.reason)"; return $res }

  $ident = Invoke-Psql -Bin $PgBin -Port $Port -User $User -Database $Database -Sql "SELECT system_identifier FROM pg_control_system();"
  if ($ident.ok -and $ident.out) { $res.instance_identity = ($ident.out -replace '\s','') }
  else { $res.instance_identity = $identityBefore }
  if ($ExpectedIdentity -and $res.instance_identity -ne $ExpectedIdentity) { $res.status='FAIL'; $res.reason="instance identity mismatch: expected $ExpectedIdentity, got $($res.instance_identity)"; Log "FAIL ${Label}: $($res.reason)"; return $res }
  if ($identityBefore -and $res.instance_identity -and $identityBefore -ne $res.instance_identity) { $res.status='FAIL'; $res.reason="post-start instance identity differs from pg_controldata"; Log "FAIL ${Label}: $($res.reason)"; return $res }

  $rev = Invoke-Psql -Bin $PgBin -Port $Port -User $User -Database $Database -Sql "SET default_transaction_read_only=on; SELECT version_num FROM academic_data_alembic_version LIMIT 1;"
  if (-not $rev.ok) { $res.status='FAIL'; $res.reason="revision query failed: $($rev.err)"; Log "FAIL ${Label}: $($res.reason)"; return $res }
  $res.revision = $rev.out.Trim()
  if ($ExpectedRevision -and $res.revision -ne $ExpectedRevision) { $res.status='FAIL'; $res.reason="revision mismatch: expected $ExpectedRevision, got $($res.revision)"; Log "FAIL ${Label}: $($res.reason)"; return $res }

  $tab = Invoke-Psql -Bin $PgBin -Port $Port -User $User -Database $Database -Sql "SET default_transaction_read_only=on; SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';"
  if (-not $tab.ok) { $res.status='FAIL'; $res.reason="table count query failed: $($tab.err)"; Log "FAIL ${Label}: $($res.reason)"; return $res }
  $res.public_tables = [int]$tab.out.Trim()
  if ($ExpectedTables -ge 0 -and $res.public_tables -ne $ExpectedTables) { $res.status='FAIL'; $res.reason="public table count mismatch: expected $ExpectedTables, got $($res.public_tables)"; Log "FAIL ${Label}: $($res.reason)"; return $res }

  $missing = @()
  foreach ($obj in ($RequiredObjects -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })) {
    $chk = Invoke-Psql -Bin $PgBin -Port $Port -User $User -Database $Database -Sql "SET default_transaction_read_only=on; SELECT CASE WHEN to_regclass('public.$obj') IS NOT NULL THEN 'present' ELSE 'missing' END;"
    if (-not $chk.ok -or $chk.out -ne 'present') { $missing += $obj }
  }
  $res.required_objects_ok = ($missing.Count -eq 0)
  if (-not $res.required_objects_ok) { $res.status='FAIL'; $res.reason="missing required objects: $($missing -join ',')"; Log "FAIL ${Label}: $($res.reason)"; return $res }

  $res.status = 'PASS'; $res.reason = 'all checks passed'
  Log "PASS ${Label}: pg=$($res.server_version) major=$($res.pg_major) identity=$($res.instance_identity) revision=$($res.revision) tables=$($res.public_tables)"
  return $res
}

$overall = 'BLOCKED'
$exitCode = 3
$configError = $null
try {
  $PgBin = Find-PgBin -Requested $PgBin
  if (-not $PgBin -or -not (Test-Path (Join-Path $PgBin 'pg_ctl.exe'))) {
    $configError = 'BLOCKED: PostgreSQL bin directory not found (set PGBIN or -PgBin)'
    Log $configError
    throw $configError
  }
  Log "PGBIN=$PgBin expected_pg_major=$ExpectedPgMajor"
  if (-not $LocalClusterDir -and -not $TempClusterDir) {
    $configError = 'SKIP: no clusters configured (set AUDIT_LOCAL_CLUSTER_DIR / AUDIT_TEMP_CLUSTER_DIR); SKIP is not PASS'
    Log $configError
    $overall = 'SKIP'; $exitCode = 2
  } else {
    $r1 = Test-OneCluster -Label 'local' -DataDir $LocalClusterDir -Port $LocalPort -Database $LocalDatabase -User $LocalUser -ExpectedRevision $ExpectedLocalRevision -ExpectedTables $ExpectedLocalTables -ExpectedIdentity $ExpectedLocalIdentity -RequiredObjects $ExpectedLocalObjects
    $script:results.Add($r1) | Out-Null
    $r2 = Test-OneCluster -Label 'temp' -DataDir $TempClusterDir -Port $TempPort -Database $TempDatabase -User $TempUser -ExpectedRevision $ExpectedTempRevision -ExpectedTables $ExpectedTempTables -ExpectedIdentity $ExpectedTempIdentity -RequiredObjects $ExpectedTempObjects
    $script:results.Add($r2) | Out-Null
    $statuses = @($r1.status, $r2.status)
    if ($statuses -contains 'FAIL') { $overall='FAIL'; $exitCode=1 }
    elseif ($statuses -contains 'BLOCKED') { $overall='BLOCKED'; $exitCode=3 }
    elseif ($statuses -contains 'SKIP') { $overall='SKIP'; $exitCode=2 }
    else { $overall='PASS'; $exitCode=0 }
  }
} catch {
  Log "EXCEPTION: $($_.Exception.Message)"
  if ($configError -like 'BLOCKED*') { $overall='BLOCKED'; $exitCode=3 }
  elseif ($configError -like 'SKIP*') { $overall='SKIP'; $exitCode=2 }
  else { $overall='FAIL'; $exitCode=1 }
} finally {
  # Stop only clusters that were actually started by this script.
  $startedArr = $script:started.ToArray()
  foreach ($entry in $startedArr) {
    if ($null -eq $entry) { continue }
    try {
      $ok = Stop-StartedCluster -Bin $PgBin -DataDir $entry.DataDir -Port $entry.Port -Label $entry.Label
      if (-not $ok) { Log "CLEANUP_FAILED $($entry.Label) port=$($entry.Port)" }
    } catch { Log "CLEANUP_EXCEPTION $($entry.Label): $($_.Exception.Message)" }
  }
  Log "FINAL overall=$overall exit=$exitCode started_count=$($startedArr.Count)"
  $resArr = @()
  foreach ($r in $script:results) { $resArr += $r }
  $stoppedArr = @()
  foreach ($entry in $startedArr) { $stoppedArr += ("{0}:{1}" -f $entry.Label, $entry.Port) }
  $summary = @{
    timestamp=(Get-Date -Format 'o'); overall=$overall; exit_code=$exitCode; config_error=$configError;
    pg_bin=$PgBin; expected_pg_major=$ExpectedPgMajor; results=$resArr;
    started_and_stopped=$stoppedArr
  }
  ($summary | ConvertTo-Json -Depth 8) | Set-Content -Path $jsonPath -Encoding UTF8
}
exit $exitCode
