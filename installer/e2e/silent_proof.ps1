# Throwaway proof: the installed app of the Build of this PR, and an update task that stopped running.
# deleted: the task is deleted, and the last round is 3 days old. The app stays open for six reads, and opens again.
# round: the task is turned off. The app opens four times with an old read in each, then a real round comes in the middle.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][ValidateSet('deleted', 'round')][string]$Case)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\test_build.ps1"
$pc = 'http://127.0.0.1:8799'
$script:bad = @()
$draft = Join-Path $env:RUNNER_TEMP "draft-$Case"
$logs = "$draft\local\Ritmelli\logs"
$journal = "$logs\diagnostics.jsonl"
$task = $Tasks[0].TrimStart('\')

function Say([string]$What) { Write-Host "$((Get-Date).ToUniversalTime().ToString('HH:mm:ss.fff')) $What" }
function Check([string]$What, [bool]$Ok) { if ($Ok) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:bad += $What } }

function Read-Told {
  if (-not (Test-Path -LiteralPath $journal)) { return }
  $share = [IO.File]::Open($journal, 'Open', 'Read', 'ReadWrite, Delete')
  try { $text = (New-Object IO.StreamReader $share, ([Text.Encoding]::UTF8)).ReadToEnd() } finally { $share.Dispose() }
  $text -split "`n" | Where-Object { $_.Trim() } | ForEach-Object { try { $_ | ConvertFrom-Json } catch { Say "a line of the journal is no JSON" } }
}
function Get-Silent { , @(Read-Told | Where-Object { $_.kind -eq 'reason' -and $_.code -eq 'updater.silent' }) }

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
  Say "opened the installed app as pid $($p.Id)"
  $p
}

function Close-App($App) {
  $null = Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' }
  $null = Send-Command $pc 'shutdown' -Timeout 10
  if (-not $App.WaitForExit(60000)) { Stop-Process -Id $App.Id -Force; throw 'the app did not exit in 60 s' }
  Check "the app closes with exit code $($App.ExitCode)" ($App.ExitCode -eq 0)
  if (-not (Wait-Until 30 { -not (Get-Listeners '127.0.0.1') })) { throw 'something still listens on 8799' }
}

# Windows logs each read of a file of the folder, with the pid that did it.
function Set-Audit([string]$Folder) {
  $null = & "$env:SystemRoot\System32\auditpol.exe" /set '/subcategory:{0CCE921D-69AE-11D9-BED3-505054503030}' /success:enable
  if ($LASTEXITCODE) { throw "auditpol exited with $LASTEXITCODE" }
  $acl = [IO.Directory]::GetAccessControl($Folder, [Security.AccessControl.AccessControlSections]::Audit)
  $everyone = New-Object Security.Principal.SecurityIdentifier 'S-1-1-0'
  $acl.AddAuditRule((New-Object Security.AccessControl.FileSystemAuditRule $everyone, 'ReadData', 'ContainerInherit, ObjectInherit', 'None', 'Success'))
  [IO.Directory]::SetAccessControl($Folder, $acl)
}

# The turns in which the app read the state, in seconds since its start: two readers read it in each turn.
function Get-Turns($App) {
  $events = Get-WinEvent -FilterHashtable @{ LogName = 'Security'; Id = 4663; StartTime = $App.StartTime } -ErrorAction SilentlyContinue |
    Where-Object { $_.Properties[6].Value -like '*\estado.json' -and [int64]$_.Properties[10].Value -eq $App.Id } | Sort-Object TimeCreated
  $turns, $last = @(), -100
  foreach ($e in $events) {
    $at = ($e.TimeCreated - $App.StartTime).TotalSeconds
    if ($at - $last -gt 10) { $turns += [math]::Round($at, 1) }
    $last = $at
  }
  , $turns
}

# Waits for that many turns, and leaves the journal the time to write.
function Wait-Turns($App, [int]$Count) {
  if (-not (Wait-Until 200 { (Get-Turns $App).Count -ge $Count })) { throw "no $Count turns: $((Get-Turns $App) -join ', ')" }
  Start-Sleep 4
  $turns = Get-Turns $App
  if ($turns.Count -ne $Count) { throw "$($turns.Count) turns, not $Count" }
  Say "$Count turns read the state, at $($turns -join ', ') s; updater.silent so far: $((Get-Silent).Count)"
}

# One round of the update task itself, as SYSTEM. No server answers it, and it leaves its time all the same.
function Invoke-Round {
  $null = Enable-ScheduledTask -TaskName $task
  $asked = Get-Date
  Start-ScheduledTask -TaskName $task
  $done = Wait-Until 25 { Get-ScheduledTaskInfo -TaskName $task | Where-Object { $_.LastRunTime -ge $asked.AddSeconds(-2) -and $_.LastTaskResult -notin 267009, 267011 } }
  $null = Disable-ScheduledTask -TaskName $task
  if (-not $done) { throw 'the round still runs after 25 s' }
  $left = [IO.File]::ReadAllText($state) | ConvertFrom-Json
  $age = ((Get-Date) - [datetime]::ParseExact($left.quando, 'yyyy-MM-ddTHH:mm:ss', $null)).TotalSeconds
  Say "a round of '$task' exited with $($done.LastTaskResult) and left estado $($left.estado), quando $($left.quando), $([math]::Round($age)) s ago"
  Check 'the round left the time of now, in the local time of the PC' ($age -ge -1 -and $age -lt 30)
}

# The state of the last round, with its time put 3 days and 1 minute back.
function Set-Old {
  $text = [IO.File]::ReadAllText($state)
  $now = ($text | ConvertFrom-Json).quando
  $old = (Get-Date).AddDays(-3).AddMinutes(-1).ToString('yyyy-MM-ddTHH:mm:ss')
  [IO.File]::WriteAllText($state, $text.Replace($now, $old))
  if (([IO.File]::ReadAllText($state) | ConvertFrom-Json).quando -ne $old) { throw 'the time did not change' }
  Say "quando is now $old, 3 days ago"
  $old
}

function Test-Silent($Record, $App, [double]$Turn) {
  Write-Host "  told $($Record | ConvertTo-Json -Compress -Depth 6)"
  $names = @($Record.numbers.PSObject.Properties.Name) -join ' '
  Check "days $($Record.numbers.days), alone in numbers, process $($Record.process), opens $($Record.opens)" ($Record.numbers.days -eq 3 -and $names -eq 'days' -and $Record.process -eq 'app' -and $Record.opens -eq $false)
  $at = ([datetimeoffset]::Parse($Record.at).LocalDateTime - $App.StartTime).TotalSeconds
  Check "told $([math]::Round($at, 1)) s after the start, in the turn of $Turn s" ([math]::Abs($at - $Turn) -lt 3)
}

$app = $null
try {
  $info, $setup = Get-Build $Build
  Check 'the build has ritmelli.machine.aftermath.updater_silent' ($info.modules -contains 'ritmelli.machine.aftermath.updater_silent')
  Set-TestHook
  New-ItemProperty -LiteralPath $HookKey -Name SoHttps -PropertyType DWord -Value 0 -Force | Out-Null
  Install $setup 0 "$env:RUNNER_TEMP\setup.log"
  $null = Disable-ScheduledTask -TaskName $task
  $where = (Get-ItemProperty -LiteralPath $Is1).InstallLocation.TrimEnd('\')
  $exe, $state = "$where\ritmelli.exe", "$where\atualizacao\estado.json"
  Say "installed $exe $($info.version), commit $($info.commit); the PC is in $((Get-TimeZone).Id), $((Get-TimeZone).BaseUtcOffset)"
  $null = New-Item -ItemType Directory -Force (Split-Path $state)
  Set-Audit (Split-Path $state)
  Invoke-Round
  if ($Case -eq 'deleted') {
    Unregister-ScheduledTask -TaskName $task -Confirm:$false
    Check "the task '$task' is gone" (-not (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue))
    $old = Set-Old
    $app = Open-App
    Wait-Turns $app 1
    Check 'none after the first read' ((Get-Silent).Count -eq 0)
    Wait-Turns $app 3
    Check 'none after three reads' ((Get-Silent).Count -eq 0)
    Wait-Turns $app 4
    $told = Get-Silent
    Check 'one after the fourth read' ($told.Count -eq 1)
    $turns = Get-Turns $app
    Test-Silent $told[0] $app $turns[3]
    Wait-Turns $app 6
    Check 'still one after the sixth read' ((Get-Silent).Count -eq 1)
    Close-App $app
    Write-Host "  aftermath.json: $([IO.File]::ReadAllText("$logs\aftermath.json").Trim() -replace '[0-9a-f]{64}', '<digest>' -replace '\s*\n', ' | ')"
    $app = Open-App
    Wait-Turns $app 5
    Check 'still one after the app opened again and read it five times' ((Get-Silent).Count -eq 1)
    Close-App $app
    Check "the task '$task' is still gone" (-not (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue))
    $text = [IO.File]::ReadAllText($journal)
    $found = @($old, 'manifest.json', '127.0.0.1:8765', $env:USERNAME, $env:COMPUTERNAME | Where-Object { $text.Contains($_) })
    Check "the journal has no time of the round, link, user or name of the PC: $($found.Count) found" (-not $found)
  } else {
    Check "the task '$task' is $((Get-ScheduledTask -TaskName $task).State)" ((Get-ScheduledTask -TaskName $task).State -eq 'Disabled')
    $null = Set-Old
    foreach ($n in 1..4) {
      $app = Open-App
      Wait-Turns $app 1
      Close-App $app
      Check "none after opening $n, with one old read" ((Get-Silent).Count -eq 0)
    }
    $app = Open-App
    Wait-Turns $app 3
    Check 'none after three old reads' ((Get-Silent).Count -eq 0)
    Invoke-Round
    Wait-Turns $app 6
    Check 'none after the round and three more reads' ((Get-Silent).Count -eq 0)
    $null = Set-Old
    Wait-Turns $app 9
    Check 'none after three old reads that follow the round' ((Get-Silent).Count -eq 0)
    Wait-Turns $app 10
    $told = Get-Silent
    Check 'one after the fourth' ($told.Count -eq 1)
    $turns = Get-Turns $app
    Test-Silent $told[0] $app $turns[9]
    Close-App $app
  }
  Check 'no reader broke' (-not @(Read-Told | Where-Object { $_.kind -eq 'fault' -and $_.where -like 'aftermath.*' }))
} catch {
  Write-Host "FAILED at line $($_.InvocationInfo.ScriptLineNumber): $_"
  $script:bad += "$_"
} finally {
  if ($app -and -not $app.HasExited) { Stop-Process -Id $app.Id -Force }
  Remove-TestHook
}
Write-Host '--- the journal, by kind'
Read-Told | Group-Object { "$($_.kind) $($_.process) $($_.where)$($_.code)" } | ForEach-Object { Write-Host "  $($_.Count) $($_.Name)" }
if ($script:bad) { $script:bad | ForEach-Object { Write-Host "WRONG $_" }; Write-Host "CASE ${Case}: WRONG"; exit 1 }
Write-Host "CASE ${Case}: OK"
exit 0
