# Throwaway proof: the app of the Build of this PR tells a round of the update task that failed only once.
# once: a round that fails, the app opened, closed and opened again; then an equal round, and the same again.
# open: the equal round comes while the app stays open, and its second read, 600 s after the first, tells it.
# long: the app closes in the middle of the read of an aftermath.json of 50 MB.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][ValidateSet('once', 'open', 'long')][string]$Case)
. "$PSScriptRoot\test_build.ps1"
$pc = 'http://127.0.0.1:8799'
$script:bad = @()
$draft = Join-Path $env:RUNNER_TEMP "draft-$Case"
$journal = "$draft\local\Ritmelli\logs\diagnostics.jsonl"
$marks = "$draft\local\Ritmelli\logs\aftermath.json"

function Say([string]$What) { Write-Host "$((Get-Date).ToUniversalTime().ToString('HH:mm:ss.fff')) $What" }
function Check([string]$What, [bool]$Ok) { if ($Ok) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:bad += $What } }

function Read-Told {
  if (Test-Path -LiteralPath $journal) { @(Get-Content -LiteralPath $journal -Encoding UTF8 | Where-Object { $_ } | ForEach-Object { try { $_ | ConvertFrom-Json } catch { } }) }
}
function Get-Updater { @(Read-Told | Where-Object { $_.kind -eq 'fault' -and $_.process -eq 'updater' }) }
function Show([string]$What, $Record) { Write-Host "  $What $($Record | ConvertTo-Json -Compress -Depth 12)" }

function Open-App([string]$Exe) {
  $local, $cache = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  try {
    $env:LOCALAPPDATA = (New-Item -ItemType Directory -Force "$draft\local").FullName
    $env:XDG_CACHE_HOME = (New-Item -ItemType Directory -Force "$draft\cache").FullName
    $p = Start-Process -FilePath $Exe -WorkingDirectory (Split-Path $Exe) -PassThru
    $null = $p.Handle
  } finally { $env:LOCALAPPDATA = $local; $env:XDG_CACHE_HOME = $cache }
  $listener = Wait-Until 90 { Get-Listeners '127.0.0.1' | Select-Object -First 1 }
  if (-not $listener -or $listener.OwningProcess -ne $p.Id) { throw "pid $($p.Id) does not listen on 8799; exited: $($p.HasExited)" }
  Say "opened $Exe as pid $($p.Id), listening $([math]::Round(((Get-Date) - $p.StartTime).TotalSeconds, 1)) s after its start"
  $p
}
function Get-Age($App) { ((Get-Date) - $App.StartTime).TotalSeconds }

function Close-App($App) {
  $null = Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' }
  $clock = [Diagnostics.Stopwatch]::StartNew()
  $null = Send-Command $pc 'shutdown' -Timeout 10
  if (-not $App.WaitForExit(60000)) { Stop-Process -Id $App.Id -Force; throw 'the app did not exit in 60 s' }
  Say "closed in $([math]::Round($clock.Elapsed.TotalSeconds, 2)) s, exit code $($App.ExitCode)"
  Check "the app exits with 0" ($App.ExitCode -eq 0)
  $end = @(Read-Told)[-1]
  Check "the journal ends with its last line: $($end.kind) $($end.cause), lost $($end.lost)" ($end.kind -eq 'end' -and $end.cause -eq 'closed')
}

# One round of the update task itself, as SYSTEM, and the state it leaves.
function Invoke-Round([string]$Manifest) {
  New-ItemProperty -LiteralPath $HookKey -Name Manifesto -Value $Manifest -Force | Out-Null
  $task = $Tasks[0].TrimStart('\')
  $null = Enable-ScheduledTask -TaskName $task
  $asked = Get-Date
  Start-ScheduledTask -TaskName $task
  $done = Wait-Until 90 { Get-ScheduledTaskInfo -TaskName $task | Where-Object { $_.LastRunTime -ge $asked.AddSeconds(-2) -and $_.LastTaskResult -notin 267009, 267011 } }
  $null = Disable-ScheduledTask -TaskName $task
  if (-not $done) { throw 'the round still runs after 90 s' }
  $text = Get-Content -LiteralPath $state -Raw -Encoding UTF8
  Say "a round of '$task' against $Manifest exited with $($done.LastTaskResult); its state: $(($text -replace '\s*\r?\n\s*', ' '))"
  ($text | ConvertFrom-Json).fault
}

function Set-Audit([string]$Folder) {
  $null = & "$env:SystemRoot\System32\auditpol.exe" /set '/subcategory:{0CCE921D-69AE-11D9-BED3-505054503030}' /success:enable
  Say "auditpol exited with $LASTEXITCODE"
  $sections = [Security.AccessControl.AccessControlSections]::Audit
  $acl = [IO.Directory]::GetAccessControl($Folder, $sections)
  $everyone = New-Object Security.Principal.SecurityIdentifier 'S-1-1-0'
  $acl.AddAuditRule((New-Object Security.AccessControl.FileSystemAuditRule $everyone, 'ReadData', 'ContainerInherit, ObjectInherit', 'None', 'Success'))
  [IO.Directory]::SetAccessControl($Folder, $acl)
}

# The reads of the state by the app, as Windows logged them.
function Get-Reads($App) {
  $events = Get-WinEvent -FilterHashtable @{ LogName = 'Security'; Id = 4663; StartTime = $App.StartTime } -ErrorAction SilentlyContinue |
    Where-Object { $_.Properties[6].Value -like '*\estado.json' -and [int64]$_.Properties[10].Value -eq $App.Id } | Sort-Object TimeCreated
  @($events | ForEach-Object { [math]::Round(($_.TimeCreated - $App.StartTime).TotalSeconds, 1) })
}

function Test-Private {
  $text = (Get-Content -LiteralPath $journal -Raw -Encoding UTF8) + (Get-Content -LiteralPath $marks -Raw -Encoding UTF8)
  $found = @('127.0.0.1:8765', 'manifest.json', 'nome-secreto', $env:USERNAME, $env:COMPUTERNAME | Where-Object { $text -like "*$_*" })
  Check "nothing of the text of the error, of the user or of the PC in the journal and in aftermath.json: $($found -join ', ')" (-not $found)
}

function Test-Read($Fault, [string]$Type, [bool]$Opens, $Left) {
  Check "process updater, where $($Fault.where), type $($Fault.fault.type), opens $($Fault.opens)" ($Fault.fault.type -eq $Type -and $Fault.opens -eq $Opens -and $Fault.where -eq $Left.where)
  $same = ($Fault.fault | ConvertTo-Json -Compress -Depth 12) -eq ($Left.fault | ConvertTo-Json -Compress -Depth 12)
  Check 'its type, lines, causes and numbers are the ones the round left' $same
}

# aftermath.json is one line, the name of the reader and the SHA-256 of the state, and nothing else.
function Test-Marks {
  $kept = [IO.File]::ReadAllText($marks)
  $digest = (Get-FileHash -LiteralPath $state -Algorithm SHA256).Hash.ToLower()
  Say "aftermath.json: $($kept.Trim())"
  Check 'aftermath.json is the digest of the state and nothing else' ($kept -ceq "{`"updater`": `"$digest`"}`n")
}

# Opens the app on the same draft, waits for its read of the state and 10 s more, and closes it.
function Invoke-Opening([int]$Faults, [string]$What) {
  $app = Open-App $exe
  $read = Wait-Until 90 { $r = @(Get-Reads $app); if ($r.Count) { , $r } }
  Start-Sleep 10
  $told = @(Get-Updater)
  Say "${What}: Windows logged reads of the state by pid $($app.Id) at $($read -join ' s, ') s after its start; $($told.Count) fault of the updater in the journal $([math]::Round((Get-Age $app), 1)) s after the start"
  Check "${What}: the app read the state, 20 s or more after its start" ($read -and @($read)[0] -ge 20)
  Check "${What}: $Faults in the journal" ($told.Count -eq $Faults)
  Close-App $app
  Check "${What}: still $Faults once closed" (@(Get-Updater).Count -eq $Faults)
  Test-Marks
}

if ($Case -eq 'long') {
  $exe = (Resolve-Path $Build).Path
  $state = Join-Path (Split-Path $exe) 'atualizacao\estado.json'
  $null = New-Item -ItemType Directory -Force (Split-Path $state), (Split-Path $marks)
  [IO.File]::WriteAllText($state, '{"estado": "parado"}')
  $line = '{"updater": "' + ('0' * 64) + "`"}`n"
  [IO.File]::WriteAllText($marks, $line * [math]::Ceiling(50MB / $line.Length))
  $before = (Get-FileHash -LiteralPath $marks).Hash
  Say "aftermath.json has $((Get-Item -LiteralPath $marks).Length) bytes"
  function Test-Held { try { [IO.File]::Open($marks, 'Open', 'Read', 'None').Close(); $false } catch [IO.IOException] { $true } }
  $app = Open-App $exe
  Check "the app does not hold aftermath.json before the first read, $([math]::Round((Get-Age $app), 1)) s after the start" (-not (Test-Held))
  $held = Wait-Until 60 { Test-Held }
  Say "the app holds aftermath.json since $([math]::Round((Get-Age $app), 1)) s after the start"
  Check 'the read began' ([bool]$held)
  Start-Sleep -Milliseconds 500
  Check 'the read goes on as the app is asked to close' (Test-Held)
  Close-App $app
  Check 'aftermath.json is as it was' ((Get-FileHash -LiteralPath $marks).Hash -eq $before)
  Check 'the journal has no fault of the read or of the updater' (-not @(Read-Told | Where-Object { $_.kind -eq 'fault' -and ($_.where -like 'aftermath.*' -or $_.process -eq 'updater') }))
} else {
  $info, $setup = Get-Build $Build
  Set-TestHook
  New-ItemProperty -LiteralPath $HookKey -Name SoHttps -PropertyType DWord -Value 0 -Force | Out-Null
  Install $setup 0 "$env:RUNNER_TEMP\setup.log"
  $null = Disable-ScheduledTask -TaskName $Tasks[0].TrimStart('\')
  $where = (Get-ItemProperty -LiteralPath $Is1).InstallLocation.TrimEnd('\')
  $exe, $state = "$where\ritmelli.exe", "$where\atualizacao\estado.json"
  Say "installed $exe $($info.version), commit $($info.commit), sha256 $((Get-FileHash -LiteralPath $exe).Hash)"
  $null = New-Item -ItemType Directory -Force (Split-Path $state)
  try { Set-Audit (Split-Path $state) } catch { Say "no audit: $_" }
  $served = New-Item -ItemType Directory -Force "$env:RUNNER_TEMP\served"
  $server = Start-Process python -ArgumentList '-m', 'http.server', '8765', '--bind', '127.0.0.1', '--directory', "`"$served`"" -WindowStyle Hidden -PassThru
  if (-not (Wait-Until 20 { Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue })) { throw 'no server on 8765' }
  $missing = 'http://127.0.0.1:8765/nome-secreto/manifest.json'
  $first = Invoke-Round $missing
  if ($Case -eq 'once') {
    Invoke-Opening 1 'the first opening'
    Invoke-Opening 1 'the second opening'
    $second = Invoke-Round $missing
    Check 'the later round left an equal fault' ((ConvertTo-Json $first -Compress -Depth 12) -ceq (ConvertTo-Json $second -Compress -Depth 12))
    Invoke-Opening 2 'the opening after a later round'
    Invoke-Opening 2 'the one after it'
    $told = @(Get-Updater)
  } else {
    $app = Open-App $exe
    $null = Wait-Until 60 { Get-Updater }
    $told = @(Get-Updater)
    Check "one fault after the first read, up $($told[0].up)" ($told.Count -eq 1 -and $told[0].up -ge 20 -and $told[0].up -lt 45)
    Test-Marks
    $second = Invoke-Round $missing
    Check 'the later round left an equal fault' ((ConvertTo-Json $first -Compress -Depth 12) -ceq (ConvertTo-Json $second -Compress -Depth 12))
    Start-Sleep -Seconds ([math]::Max(0, $told[0].up + 612 - (Get-Age $app)))
    $told = @(Get-Updater)
    Say "$($told.Count) faults of the updater $([math]::Round((Get-Age $app), 1)) s after the start; reads of the state at $(@(Get-Reads $app) -join ' s, ') s"
    Check "the second read told it, $([math]::Round($told[-1].up - $told[0].up, 1)) s after the first" ($told.Count -eq 2 -and [math]::Abs($told[-1].up - $told[0].up - 600) -lt 3)
    Test-Marks
    Close-App $app
  }
  $told | ForEach-Object { Show 'told' $_ }
  Test-Read $told[0] 'HTTPError' $true $first
  Test-Read $told[-1] 'HTTPError' $true $second
  Check 'no read broke' (-not @(Read-Told | Where-Object where -like 'aftermath.*'))
  Test-Private
  $server | Stop-Process -Force -ErrorAction SilentlyContinue
}
Write-Host "--- the journal, by kind"
Read-Told | Group-Object { "$($_.kind) $($_.process) $($_.where)$($_.code)" } | ForEach-Object { Write-Host "  $($_.Count) $($_.Name)" }
if ($script:bad) { $script:bad | ForEach-Object { Write-Host "WRONG $_" }; Write-Host "CASE ${Case}: WRONG"; exit 1 }
Write-Host "CASE ${Case}: OK"
exit 0
