# Throwaway diagnosis: rounds of the update task that break before and after their log opens, next to a good one.
# log: a good round, two that break with the log open, one whose log is a folder, by the task and by this script.
# limit: a log that another process holds, a state that cannot be written, and the time limit of the task.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][ValidateSet('log', 'limit')][string]$Case)
. "$PSScriptRoot\test_build.ps1"
$url = 'http://127.0.0.1:8765'
$task = $Tasks[0].TrimStart('\')
$plain = New-Object Text.UTF8Encoding $false
$operational = 'Microsoft-Windows-TaskScheduler/Operational'

function Say([string]$What) { Write-Host "$((Get-Date).ToUniversalTime().ToString('HH:mm:ss.fff')) $What" }
function Get-Exes { Get-CimInstance Win32_Process -Filter "Name = 'ritmelli.exe'" }
function Read-Left {
  if (-not (Test-Path -LiteralPath $state -PathType Leaf)) { return 'there is no such file' }
  [IO.File]::ReadAllText($state, $plain) -replace '\s*\r?\n\s*', ' '
}
function Set-Manifest([string]$Version) { New-ItemProperty -LiteralPath $HookKey -Name Manifesto -Value "$url/v$Version/manifest.json" -Force | Out-Null }

function Start-Watcher([switch]$Here) {
  $script:here = [bool]$Here
  $script:watch = (New-Item -ItemType Directory "$env:RUNNER_TEMP\watch-$([guid]::NewGuid().ToString('N').Substring(0, 8))").FullName
  $argv = "-I `"$PSScriptRoot\hang_watcher.py`" `"$watch`" `"$spy`""
  if ($Here) { $null = Start-Process -FilePath $python -ArgumentList $argv -WindowStyle Hidden -PassThru } else {
    $action = New-ScheduledTaskAction -Execute $python -Argument $argv
    $null = Register-ScheduledTask -TaskName 'Round watcher' -Action $action -User 'NT AUTHORITY\SYSTEM' -RunLevel Highest -Force
    Start-ScheduledTask -TaskName 'Round watcher'
  }
  if (-not (Wait-Until 60 { Test-Path -LiteralPath "$watch\ready" })) { throw 'the watcher did not start' }
  Start-Sleep 1
  Say "the watcher runs as $([IO.File]::ReadAllText("$watch\ready"))"
}
function Show-Windows($Seen) {
  $all = @($Seen.windows | Where-Object { $_ })
  Say "windows of ritmelli.exe so far: $($all.Count)"
  foreach ($w in $all) {
    Write-Host "  class $($w.class), visible $($w.visible), on $($w.place), pid $($w.pid), thread $($w.tid), $($w.at) s after the watcher began"
    foreach ($line in ($w.texts -join "`n") -split "\r?\n") { Write-Host "    | $line" }
  }
}
function Show-Live {
  if (Test-Path -LiteralPath "$watch\live.json") { Show-Windows ([IO.File]::ReadAllText("$watch\live.json", $plain) | ConvertFrom-Json) } else { Say 'windows of ritmelli.exe so far: 0' }
}
function Stop-Watcher {
  $null = New-Item -ItemType File -Force "$watch\stop"
  if (-not (Wait-Until 60 { Test-Path -LiteralPath "$watch\seen.json" })) { Say 'the watcher did not write what it saw'; return }
  if (-not $script:here) { Unregister-ScheduledTask -TaskName 'Round watcher' -Confirm:$false }
  $seen = [IO.File]::ReadAllText("$watch\seen.json", $plain) | ConvertFrom-Json
  $tried = @($seen.tried | Where-Object { $_.class -eq '#32770' })
  Say "the watcher looked $($seen.looks) times at $($seen.places -join ', '); a dialog of its own, to try it: $(if ($tried) { 'seen' } else { 'NOT SEEN' })"
  foreach ($p in $seen.processes) { Write-Host "  ritmelli.exe pid $($p.pid), seen for $([math]::Round($p.last - $p.first, 1)) s" }
  Show-Windows $seen
}
function Get-Spy([int]$Id) {
  [IO.File]::WriteAllText("$watch\spy-$Id.ask", '')
  if (-not (Wait-Until 160 { Test-Path -LiteralPath "$watch\spy-$Id.txt" })) { Say 'py-spy wrote nothing'; return }
  foreach ($line in [IO.File]::ReadAllText("$watch\spy-$Id.txt", $plain) -split "\r?\n") { Write-Host "    | $line" }
  Remove-Item -LiteralPath "$watch\spy-$Id.txt"
}
function Show-Hang([string]$When) {
  foreach ($p in @(Get-Exes)) {
    Say "$When`: pid $($p.ProcessId), session $($p.SessionId), began $($p.CreationDate.ToUniversalTime().ToString('HH:mm:ss.fff')), $($p.CommandLine)"
    Get-Spy $p.ProcessId
  }
  Show-Live
}

# One round by the task. True when it ended by itself.
function Invoke-Round([string]$What, [int]$Seconds, [string]$Name = $task) {
  $since = (Get-ScheduledTaskInfo -TaskName $Name).LastRunTime
  Start-Sleep 2
  $clock = [Diagnostics.Stopwatch]::StartNew()
  Start-ScheduledTask -TaskName $Name
  $done = Wait-Until $Seconds {
    $i = Get-ScheduledTaskInfo -TaskName $Name
    if ($i.LastRunTime -ne $since -and $i.LastTaskResult -notin 267009, 267011 -and -not @(Get-Exes).Count) { $i }
  }
  $took = [math]::Round($clock.Elapsed.TotalSeconds, 1)
  if ($done) { Say "RESULT ${What}: over after $took s at most, with $($done.LastTaskResult)" } else { Say "RESULT ${What}: STILL RUNS after $took s" }
  Say "  estado.json: $(Read-Left)"
  [bool]$done
}
function Stop-Round([string]$Name = $task) {
  Stop-ScheduledTask -TaskName $Name
  $gone = Wait-Until 30 { if (-not @(Get-Exes).Count) { $true } }
  Say "ended by hand: $([bool]$gone)"
}
function Show-Events {
  Say 'what the Task Scheduler logged'
  Get-WinEvent -LogName $operational -ErrorAction SilentlyContinue | Where-Object { $_.Id -in 100, 102, 103, 110, 111, 129, 201, 202, 203, 322, 323, 328, 329, 330 -and $_.Message -like '*Ritmelli Atualiza*' } |
    Sort-Object RecordId | ForEach-Object { Write-Host "  $($_.TimeCreated.ToUniversalTime().ToString('HH:mm:ss.fff')) $($_.Id) $(($_.Message -replace '\s+', ' '))" }
}
function Set-LogFolder {
  if (Test-Path -LiteralPath $log -PathType Leaf) { Move-Item -LiteralPath $log "$env:RUNNER_TEMP\atualizador-$([guid]::NewGuid().ToString('N').Substring(0, 8)).log" }
  $null = New-Item -ItemType Directory -Force $log
}

$info, $setup = Get-Build (Resolve-Path $Build).Path
Set-TestHook
New-ItemProperty -LiteralPath $HookKey -Name SoHttps -PropertyType DWord -Value 0 -Force | Out-Null
Install $setup 0 "$env:RUNNER_TEMP\setup-round.log"
$where = (Get-ItemProperty -LiteralPath $Is1).InstallLocation.TrimEnd('\')
$exe, $folder = "$where\ritmelli.exe", "$where\atualizacao"
$state, $log = "$folder\estado.json", "$folder\atualizador.log"
$null = New-Item -ItemType Directory -Force $folder
Say "installed $exe $($info.version), commit $($info.commit)"
$null = & "$env:SystemRoot\System32\wevtutil.exe" set-log $operational /enabled:true

python -m pip install --quiet --disable-pip-version-check pycryptodomex==3.24.2 py-spy==0.4.1
if ($LASTEXITCODE) { throw "pip exited with $LASTEXITCODE" }
$python = python -c 'import sys; print(sys.executable)'
$spy = Join-Path (Split-Path $python) 'Scripts\py-spy.exe'
if (-not (Test-Path -LiteralPath $spy)) { $spy = (Get-Command py-spy.exe).Source }
Say "py-spy: $spy; python: $python"
$served = (New-Item -ItemType Directory -Force "$env:RUNNER_TEMP\served").FullName
$text = "$env:RUNNER_TEMP\not-a-program.txt"
[IO.File]::WriteAllText($text, 'this is not a program')
$public = python "$PSScriptRoot\hang_manifests.py" $url $served '0.900.0=' "0.900.6=$text"
if ($LASTEXITCODE -or -not $public) { throw "hang_manifests.py exited with $LASTEXITCODE" }
New-ItemProperty -LiteralPath $HookKey -Name Chave -Value $public -Force | Out-Null
$server = Start-Process python -ArgumentList '-m', 'http.server', '8765', '--bind', '127.0.0.1', '--directory', "`"$served`"" -WindowStyle Hidden -PassThru
if (-not (Wait-Until 20 { Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue })) { throw 'no server on 8765' }

$xml = Export-ScheduledTask -TaskName $task
Say "the task as installed: $(@([regex]::Matches($xml, '<(MultipleInstancesPolicy|ExecutionTimeLimit|Interval|Arguments)>[^<]*') | ForEach-Object Value) -join ' ')"
Start-Watcher
Set-Manifest '0.900.0'
$null = Invoke-Round 'a good round' 90

if ($Case -eq 'log') {
  Set-Manifest '0.0.0'
  $null = Invoke-Round 'a round that breaks in the check, its log open' 90
  Set-Manifest '0.900.6'
  $null = Invoke-Round 'a round that breaks at the setup, its log open' 120
  Write-Host "  log: $((Get-Content -LiteralPath $log -Tail 8) -join ' / ')"
  Set-Manifest '0.900.0'
  Set-LogFolder
  if (-not (Invoke-Round 'a round whose log is a folder' 20)) {
    Show-Hang 'the round that stays'
    Start-ScheduledTask -TaskName $task
    Start-Sleep 5
    Say "asked for another round while it runs: ritmelli.exe running: $(@(Get-Exes).Count)"
    $gone = Wait-Until 360 { if (-not @(Get-Exes).Count) { $true } }
    Say "RESULT left alone for 6 more minutes: $(if ($gone) { 'it ended by itself' } else { 'IT STILL RUNS' })"
    Show-Hang 'the same round, later'
    Stop-Round
  }
  Stop-Watcher
  Start-Watcher -Here
  $p = Start-Process -FilePath $exe -ArgumentList '--atualizador' -PassThru
  $null = $p.Handle
  if ($p.WaitForExit(20000)) { Say "RESULT the same round, started by this script: ended by itself with $($p.ExitCode) in $([math]::Round(($p.ExitTime - $p.StartTime).TotalSeconds, 1)) s" } else {
    Say 'RESULT the same round, started by this script: STILL RUNS after 20 s'
    Show-Hang 'started by this script'
    $null = & "$env:SystemRoot\System32\taskkill.exe" /PID $p.Id
    if ($p.WaitForExit(15000)) { Say "its window asked to close: ended with $($p.ExitCode)" } else { Say 'its window asked to close: still runs'; Stop-Process -Id $p.Id -Force }
  }
  Stop-Watcher
}

if ($Case -eq 'limit') {
  $held = [IO.File]::Open($log, 'OpenOrCreate', 'ReadWrite', 'None')
  $ended = Invoke-Round 'a round whose log another process holds' 25
  if (-not $ended) { Show-Hang 'the round that stays'; Stop-Round }
  $held.Close()
  $null = Invoke-Round 'a good round after it' 90

  Move-Item -LiteralPath $state "$env:RUNNER_TEMP\estado.json"
  $null = New-Item -ItemType Directory $state
  $ended = Invoke-Round 'a round with its log open whose state cannot be written' 120
  if (-not $ended) { Show-Hang 'the round that stays'; Stop-Round }
  Remove-Item -LiteralPath $state -Recurse -Force

  $short = 'Ritmelli Atualiza Limite'
  $null = Register-ScheduledTask -TaskName $short -Xml ($xml.Replace('PT2H', 'PT1M') -replace '<URI>[^<]*</URI>', '')
  Say "a copy of the task: $(@([regex]::Matches((Export-ScheduledTask -TaskName $short), '<ExecutionTimeLimit>[^<]*') | ForEach-Object Value))"
  Set-LogFolder
  $ended = Invoke-Round 'a round whose log is a folder, in a copy of the task with a limit of 1 min in place of 2 h' 150 $short
  if (-not $ended) { Show-Hang 'past the limit'; Stop-Round $short }
  Remove-Item -LiteralPath $log -Recurse -Force
  $null = Invoke-Round 'a good round of the task of the app after it' 90
  Unregister-ScheduledTask -TaskName $short -Confirm:$false
  Stop-Watcher
}

Show-Events
$server | Stop-Process -Force -ErrorAction SilentlyContinue
Write-Host "CASE ${Case}: DONE"
exit 0
