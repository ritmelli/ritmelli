# Throwaway proof: what the app of this Build tells of an update task that keeps failing. Each state is the one
# that a real round of the task, as SYSTEM, left on this runner.
# days: a fault with failed setups, a second read 600 s later, the app opened again, and a round 3 days later.
# rounds: the three cases with no fault, a round that only waits, and one that broke before it started.
# reached: a failed download, a refused setup and a version given up, for the app of that version and for the
#   one of the version before; then the eight planted secrets.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][ValidateSet('days', 'rounds', 'reached')][string]$Case)
. "$PSScriptRoot\test_build.ps1"
$pc, $url = 'http://127.0.0.1:8799', 'http://127.0.0.1:8765'
$script:bad = @()
$task = $Tasks[0].TrimStart('\')
$plain = New-Object Text.UTF8Encoding $false

function Say([string]$What) { Write-Host "$((Get-Date).ToUniversalTime().ToString('HH:mm:ss.fff')) $What" }
function Check([string]$What, $Ok) { if ($Ok) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:bad += $What } }

# A new data folder, as a PC that never opened the app.
function Set-Draft([string]$Name) {
  $script:draft = Join-Path $env:RUNNER_TEMP "draft-$Name"
  $script:journal = "$draft\local\Ritmelli\logs\diagnostics.jsonl"
  $script:marks = "$draft\local\Ritmelli\logs\aftermath.json"
  $script:faults, $script:failing = 0, 0
}

function Read-Told {
  if (Test-Path -LiteralPath $journal) { @(Get-Content -LiteralPath $journal -Encoding UTF8 | Where-Object { $_ } | ForEach-Object { try { $_ | ConvertFrom-Json } catch { Write-Host "a broken line: $_" } }) }
}
function Get-Faults { @(Read-Told | Where-Object { $_.kind -eq 'fault' -and $_.process -eq 'updater' }) }
function Get-Failing { @(Read-Told | Where-Object { $_.code -like 'updater.*' }) }

function Open-App {
  $local, $cache = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  try {
    $env:LOCALAPPDATA = (New-Item -ItemType Directory -Force "$draft\local").FullName
    $env:XDG_CACHE_HOME = (New-Item -ItemType Directory -Force "$draft\cache").FullName
    $p = Start-Process -FilePath $exe -WorkingDirectory (Split-Path $exe) -PassThru
    $null = $p.Handle
  } finally { $env:LOCALAPPDATA = $local; $env:XDG_CACHE_HOME = $cache }
  $listener = Wait-Until 90 { Get-Listeners '127.0.0.1' | Select-Object -First 1 }
  if (-not $listener -or $listener.OwningProcess -ne $p.Id) { throw "pid $($p.Id) does not listen on 8799; exited: $($p.HasExited)" }
  Say "opened the app as pid $($p.Id), listening $([math]::Round(((Get-Date) - $p.StartTime).TotalSeconds, 1)) s after its start"
  $p
}
function Get-Age($App) { ((Get-Date) - $App.StartTime).TotalSeconds }
function Wait-Window { $null = Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' } }

function Close-App($App) {
  Wait-Window
  $null = Send-Command $pc 'shutdown' -Timeout 10
  if (-not $App.WaitForExit(60000)) { Stop-Process -Id $App.Id -Force; throw 'the app did not exit in 60 s' }
  $end = @(Read-Told)[-1]
  Check "the app closed with exit code $($App.ExitCode), and the journal ends with: $($end.kind) $($end.cause), lost $($end.lost)" ($App.ExitCode -eq 0 -and $end.kind -eq 'end' -and $end.cause -eq 'closed' -and $end.lost -eq 0)
}

# The state, read without holding it against the task that swaps it.
function Get-Left {
  $file = [IO.File]::Open($state, 'Open', 'Read', 'ReadWrite, Delete')
  try { $text = (New-Object IO.StreamReader $file, $plain).ReadToEnd() } finally { $file.Close() }
  $text
}
function Get-Digest { (Get-FileHash -LiteralPath $state -Algorithm SHA256).Hash.ToLower() }
function Set-Age([double]$Days) {
  [IO.File]::SetLastWriteTimeUtc($state, [DateTime]::UtcNow.AddDays(-$Days).AddHours(-1))
  Say "the state is now $Days days and 1 hour old"
}

function Start-Round([string]$Version) {
  $path = if ($Version) { "v$Version" } else { 'nome-secreto' }
  New-ItemProperty -LiteralPath $HookKey -Name Manifesto -Value "$url/$path/manifest.json" -Force | Out-Null
  Start-Sleep 2
  $null = Enable-ScheduledTask -TaskName $task
  $script:last = (Get-ScheduledTaskInfo -TaskName $task).LastRunTime
  Start-ScheduledTask -TaskName $task
}
function Wait-Round([string]$What, [int]$Seconds = 120) {
  $done = Wait-Until $Seconds { $i = Get-ScheduledTaskInfo -TaskName $task; if ($i.LastRunTime -ne $script:last -and $i.LastTaskResult -notin 267009, 267011) { $i } }
  if (-not $done) { Say "NOTE the round still runs after $Seconds s, ended by hand"; Stop-ScheduledTask -TaskName $task }
  $null = Disable-ScheduledTask -TaskName $task
  $text = Get-Left
  Say "round, $What`: exit code $($done.LastTaskResult); state: $(($text -replace '\s*\r?\n\s*', ' '))"
  $text | ConvertFrom-Json
}

function Set-Audit([string]$Folder) {
  $null = & "$env:SystemRoot\System32\auditpol.exe" /set '/subcategory:{0CCE921D-69AE-11D9-BED3-505054503030}' /success:enable
  $acl = [IO.Directory]::GetAccessControl($Folder, [Security.AccessControl.AccessControlSections]::Audit)
  $everyone = New-Object Security.Principal.SecurityIdentifier 'S-1-1-0'
  $acl.AddAuditRule((New-Object Security.AccessControl.FileSystemAuditRule $everyone, 'ReadData', 'ContainerInherit, ObjectInherit', 'None', 'Success'))
  [IO.Directory]::SetAccessControl($Folder, $acl)
}
# The reads of the state by the app, as Windows logged them, in seconds after its start.
function Get-Reads($App) {
  $events = Get-WinEvent -FilterHashtable @{ LogName = 'Security'; Id = 4663; StartTime = $App.StartTime } -ErrorAction SilentlyContinue |
    Where-Object { $_.Properties[6].Value -like '*\estado.json' -and [int64]$_.Properties[10].Value -eq $App.Id } | Sort-Object TimeCreated
  @($events | ForEach-Object { [math]::Round(($_.TimeCreated - $App.StartTime).TotalSeconds, 1) })
}

# What the journal has more than at the last call: so many faults of the updater, and one updater.failing with
# these two numbers, or none.
function Test-Told([string]$What, [int]$Faults, $Numbers) {
  $allFaults, $allFailing = @(Get-Faults), @(Get-Failing)
  $newFaults = @($allFaults | Select-Object -Skip $script:faults)
  $newFailing = @($allFailing | Select-Object -Skip $script:failing)
  $script:faults, $script:failing = $allFaults.Count, $allFailing.Count
  foreach ($each in $newFaults + $newFailing) { Write-Host "  told: $($each | ConvertTo-Json -Compress -Depth 12)" }
  $want = if ($null -ne $Numbers) { "1 updater.failing with days $($Numbers[0]) and setups_failed $($Numbers[1])" } else { 'no updater.failing' }
  $ok = $newFaults.Count -eq $Faults
  if ($null -ne $Numbers) {
    $one = $newFailing[0]
    $names = @($one.numbers.PSObject.Properties.Name | Sort-Object) -join ','
    $ok = $ok -and $newFailing.Count -eq 1 -and $one.code -eq 'updater.failing' -and $one.kind -eq 'reason' -and $one.opens -eq $false -and
      $names -eq 'days,setups_failed' -and $one.numbers.days -eq $Numbers[0] -and $one.numbers.setups_failed -eq $Numbers[1]
    if ($Faults -and $ok) { $ok = $one.up -ge $newFaults[0].up -and $one.up - $newFaults[0].up -lt 0.5 }
  } else { $ok = $ok -and $newFailing.Count -eq 0 }
  Check "${What}: $Faults fault of the updater and $want; found $($newFaults.Count) and $($newFailing.Count)" $ok
}
function Test-NoError { Check 'no reader broke' (-not @(Read-Told | Where-Object where -like 'aftermath.*')) }
function Test-Mark([switch]$Exact) {
  $kept = [IO.File]::ReadAllText($marks)
  Say "aftermath.json: $($kept.Trim())"
  Check 'aftermath.json holds the digest of the state of now' (($kept | ConvertFrom-Json).updater.seen -ceq (Get-Digest))
  if ($Exact) { Check 'aftermath.json holds the digest and nothing else' ($kept -ceq "{`"updater`": {`"seen`": `"$(Get-Digest)`"}}`n") }
}
function Test-SameFault($Left) {
  $told = @(Get-Faults)[-1]
  $same = $told.where -eq $Left.fault.where -and ($told.fault | ConvertTo-Json -Compress -Depth 12) -eq ($Left.fault.fault | ConvertTo-Json -Compress -Depth 12)
  Check "the fault is the one the round left: where $($told.where), type $($told.fault.type)" $same
}
function Test-Private {
  $text = (Get-Content -LiteralPath $journal -Raw -Encoding UTF8) + [IO.File]::ReadAllText($marks)
  $found = @('127.0.0.1:8765', 'manifest.json', 'nome-secreto', $env:USERNAME, $env:COMPUTERNAME | Where-Object { $text -like "*$_*" })
  Check "no address, user or PC in the journal and in aftermath.json: $($found -join ', ')" (-not $found)
}

# The app opened, a round while it is open when there is one, its read of the state, and the app closed.
function Invoke-Opening([string]$What, [int]$Faults, $Numbers, [scriptblock]$During, [switch]$Bare) {
  $app = Open-App
  if ($During) { $null = & $During }
  $read = @(Wait-Until 90 { $r = @(Get-Reads $app); if ($r.Count) { , $r } })
  Start-Sleep 4
  Check "${What}: the app read the state $($read[0]) s after its start" ($read.Count -and $read[0] -ge 20)
  Test-Told $What $Faults $Numbers
  Close-App $app
  Test-Told "$What, once closed" 0 $null
  Test-Mark -Exact:$Bare
  Test-NoError
}

$info, $setup = Get-Build (Resolve-Path $Build).Path
Set-TestHook
New-ItemProperty -LiteralPath $HookKey -Name SoHttps -PropertyType DWord -Value 0 -Force | Out-Null
Install $setup 0 "$env:RUNNER_TEMP\setup-failing.log"
$null = Disable-ScheduledTask -TaskName $task
$where = (Get-ItemProperty -LiteralPath $Is1).InstallLocation.TrimEnd('\')
$exe, $folder = "$where\ritmelli.exe", "$where\atualizacao"
$state, $versionFile = "$folder\estado.json", "$where\_internal\version.txt"
Say "installed $exe $($info.version), commit $($info.commit), sha256 $((Get-FileHash -LiteralPath $exe).Hash)"
$null = New-Item -ItemType Directory -Force $folder
Set-Audit $folder

python -m pip install --quiet --disable-pip-version-check pycryptodomex==3.24.2
if ($LASTEXITCODE) { throw "pip exited with $LASTEXITCODE" }
$served = (New-Item -ItemType Directory -Force "$env:RUNNER_TEMP\served").FullName
$ends, $text = "$env:SystemRoot\System32\where.exe", "$env:RUNNER_TEMP\not-a-program.txt"
[IO.File]::WriteAllText($text, 'this is not a program')
$public = python "$PSScriptRoot\failing_manifests.py" $url $served "0.900.5=$ends" "0.900.6=$text" "0.900.7=$ends" '0.900.8='
if ($LASTEXITCODE -or -not $public) { throw "failing_manifests.py exited with $LASTEXITCODE" }
New-ItemProperty -LiteralPath $HookKey -Name Chave -Value $public -Force | Out-Null
$server = Start-Process python -ArgumentList '-m', 'http.server', '8765', '--bind', '127.0.0.1', '--directory', "`"$served`"" -WindowStyle Hidden -PassThru
if (-not (Wait-Until 20 { Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue })) { throw 'no server on 8765' }

if ($Case -eq 'days') {
  Set-Draft 'days'
  [IO.File]::WriteAllText($state, '{"estado": "parado", "falhas": {"0.900.5": 1, "0.900.7": 1, "0.899.9": 4}}')
  Start-Round ''
  $left = Wait-Round 'the manifest is not there, with setups that failed before'
  Check 'it left a fault, and the failed setups stay' ($left.fault -and $left.falhas.'0.900.5' -eq 1)
  Set-Age 3
  $app = Open-App
  $null = Wait-Until 60 { Get-Failing }
  Start-Sleep 4
  $first = @(Get-Failing)[0].up
  Test-Told "the first read, $first s after the start" 1 @(0, 2)
  Test-SameFault $left
  Start-Sleep -Seconds ([math]::Max(0, $first + 612 - (Get-Age $app)))
  $reads = @(Get-Reads $app)
  Check "Windows logged reads of the state by the app at $($reads -join ' s, ') s: two, 600 s apart" ($reads.Count -ge 2 -and [math]::Abs($reads[-1] - $reads[0] - 600) -lt 3)
  Test-Told 'the second read' 0 $null
  Close-App $app
  Test-Mark
  Invoke-Opening 'the app opened again' 0 $null
  Start-Round ''
  $left = Wait-Round 'a later one that fails, 3 days after the first'
  Invoke-Opening 'after a round 3 days later' 1 @(3, 2)
  Test-SameFault $left
  Test-Private
}

if ($Case -eq 'rounds') {
  Set-Draft 'rounds'
  $installer = "$folder\Ritmelli-0.900.5-setup.exe"
  $app = Open-App
  Wait-Window
  Start-Round '0.900.5'
  $ready = Wait-Until 60 { if ((Test-Path -LiteralPath $state) -and ((Get-Left) | ConvertFrom-Json).estado -eq 'pronta') { $true } }
  [IO.File]::WriteAllText($installer, 'changed after its check')
  Say "the setup was checked: $ready, and it is changed now, $([math]::Round((Get-Age $app), 1)) s after the start of the app"
  Close-App $app
  $left = Wait-Round 'the setup changed after its check'
  Check "case 1 left only a text: $($left.erro)" ($left.erro -like '*changed after it was checked*' -and -not $left.fault -and $left.estado -eq 'parado')
  Set-Age 2
  Invoke-Opening 'case 1, a setup that changed after its check' 0 @(0, 0)

  Start-Round '0.900.5'
  $left = Wait-Round 'it starts a setup that ends without its version'
  Check 'the setup was started' ($left.estado -eq 'instalando' -and $left.pid)
  $waits = {
    Start-Round '0.900.5'
    $script:left = Wait-Round 'with the app open'
    Check "it only waits for the app to close: no text, no fault, falhas $($script:left.falhas.'0.900.5')" ($script:left.estado -eq 'pronta' -and -not $script:left.erro -and -not $script:left.fault -and $script:left.falhas.'0.900.5' -eq 1)
  }
  Invoke-Opening 'case 2, a setup that ended without its version' 0 @(2, 1) $waits
  $before = Get-Digest
  Invoke-Opening 'a later round that only waits' 0 $null $waits
  Check 'that later round left another state' ($before -ne (Get-Digest))

  Start-Round '0.900.5'
  $left = Wait-Round 'it starts the setup again'
  Check 'the setup was started again' ($left.estado -eq 'instalando')
  Start-Round '0.900.5'
  $left = Wait-Round 'the second failed setup'
  Check "case 3 left only a text: $($left.erro)" ($left.erro -like '*failed 2 times; waiting for the next version*' -and -not $left.fault -and $left.falhas.'0.900.5' -eq 2)
  Invoke-Opening 'case 3, a version given up' 0 @(2, 2)

  Start-Round '0.900.7'
  $left = Wait-Round 'it starts the setup of a later version'
  Check 'that setup was started' ($left.estado -eq 'instalando')
  Move-Item -LiteralPath "$folder\atualizador.log" "$env:RUNNER_TEMP\atualizador.log"
  $null = New-Item -ItemType Directory "$folder\atualizador.log"
  Start-Round '0.900.7'
  $left = Wait-Round 'its log does not open' 45
  Check "it broke before it started, and the state still says $($left.estado): $($left.erro)" ($left.estado -eq 'instalando' -and $left.erro -and $left.fault.where -eq 'round')
  Invoke-Opening 'a round that broke before it started' 1 @(2, 2)
  Test-SameFault $left
  Test-Private
}

if ($Case -eq 'reached') {
  $mine = [IO.File]::ReadAllText($versionFile)
  # The same state, first for the app of the version it failed about, then for the one before.
  function Test-Both([string]$What, [string]$Version, [int]$Faults, $Numbers) {
    [IO.File]::WriteAllText($versionFile, $mine.Replace($info.version, $Version))
    Set-Draft "reached-$Version"
    Invoke-Opening "$What of $Version, in the app of $([IO.File]::ReadAllText($versionFile).Trim())" 0 $null -Bare
    [IO.File]::WriteAllText($versionFile, $mine)
    Set-Draft "ahead-$Version"
    Invoke-Opening "$What of $Version, in the app of $([IO.File]::ReadAllText($versionFile).Trim())" $Faults $Numbers
    if ($Faults) { Test-SameFault (Get-Left | ConvertFrom-Json) }
  }
  Start-Round '0.900.6'
  $left = Wait-Round 'Windows refuses to start the setup'
  Check "the start of the setup failed: $($left.erro)" ($left.fault.where -eq 'round' -and $left.fault.fault.frames.function -contains '_install' -and $left.fault.fault.numbers.winerror)
  Test-Both 'a setup that Windows refused to start' '0.900.6' 1 @(0, 0)

  Start-Round '0.900.8'
  $left = Wait-Round 'the setup is not on the server' 150
  Check "the download failed: $($left.erro)" ($left.fault.where -eq 'download')
  Test-Both 'a failed download' '0.900.8' 1 @(0, 0)

  foreach ($n in 1..3) { Start-Round '0.900.5'; $left = Wait-Round "$n of 3 with a setup that ends without its version" }
  Check "the version was given up: $($left.erro)" ($left.erro -like '*failed 2 times; waiting for the next version*' -and -not $left.fault)
  Test-Both 'a version given up' '0.900.5' 0 @(0, 2)

  $secrets = 'Nome Secreto', 'busca secreta', 'https://youtu.be/dQw4w9WgXcQ', 'dQw4w9WgXcQ', 'Microfone Secreto (USB)', 'fulano', 'C:\Users\fulano\Music\Nome Secreto.m4a', 'tok_segredo'
  function Find-Secrets([string]$Text) { @($secrets | Where-Object { $Text.IndexOf($_, [StringComparison]::OrdinalIgnoreCase) -ge 0 -or $Text.IndexOf($_.Replace('\', '\\'), [StringComparison]::OrdinalIgnoreCase) -ge 0 }) }
  function Test-Secrets([string]$How, [int]$Faults, $Numbers, [switch]$Refused) {
    Start-Round ''
    $null = Wait-Round "the manifest is not there, before the secrets of '$How'"
    python "$PSScriptRoot\failing_secrets.py" $How $state
    if ($LASTEXITCODE) { throw "failing_secrets.py exited with $LASTEXITCODE" }
    $planted = @(Find-Secrets (Get-Left)).Count
    Check "the state of '$How' has the eight secrets, by the same search: $planted" ($planted -eq 8)
    Set-Draft "secrets-$How"
    if ($Refused) {
      $app = Open-App
      $null = Wait-Until 60 { @(Read-Told | Where-Object where -eq 'aftermath.updater').Count }
      Start-Sleep 4
      Test-Told "the secrets of '$How'" $Faults $Numbers
      $broke = @(Read-Told | Where-Object where -like 'aftermath.*')
      Check "the state is refused as a whole: $($broke.Count) fault, $($broke[0].where) $($broke[0].fault.type)" ($broke.Count -eq 1 -and $broke[0].fault.type -eq 'ValueError')
      Close-App $app
    } else { Invoke-Opening "the secrets of '$How'" $Faults $Numbers }
    $told = [IO.File]::ReadAllText($journal, $plain)
    $kept = if (Test-Path -LiteralPath $marks) { [IO.File]::ReadAllText($marks, $plain) } else { '' }
    Say "the journal has $($told.Length) characters, aftermath.json $($kept.Length): $($kept.Trim())"
    Check "no secret in the journal: $(@(Find-Secrets $told) -join ', ')" (-not @(Find-Secrets $told))
    Check "no secret in aftermath.json: $(@(Find-Secrets $kept) -join ', ')" (-not @(Find-Secrets $kept))
  }
  Test-Secrets 'fault' 1 @(0, 1)
  Test-Secrets 'count' 0 @(0, 4)
  Test-Secrets 'where' 0 $null -Refused
}

$server | Stop-Process -Force -ErrorAction SilentlyContinue
Say 'the journal of the last draft, by kind'
Read-Told | Group-Object { "$($_.kind) $($_.process) $($_.where)$($_.code)" } | ForEach-Object { Write-Host "  $($_.Count) $($_.Name)" }
if ($script:bad) { $script:bad | ForEach-Object { Write-Host "WRONG $_" }; Write-Host "CASE ${Case}: WRONG"; exit 1 }
Write-Host "CASE ${Case}: OK"
exit 0
