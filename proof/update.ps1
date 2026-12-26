# Item 4: the update from 0.900.1 to 0.900.2, two test builds of the head, with the functions of installer/e2e/crossing.ps1.
# Its last line puts a folder in the place of atualizador.log, so that the round raises in the installed exe, as SYSTEM.
# With -Main it does only that line, first with one build of main, to show what the watcher sees there, and then with
# one build of the head, from -Then, installed over it.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$From, [Parameter(Mandatory)][string]$Work, [Parameter(Mandatory)][string]$Head, [switch]$Main, [string]$Then, [string]$ThenHead)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..").Path
$E2e = "$root\installer\e2e"
# it dot-sources crossing_photo.ps1, whose param block leaves an empty $Proof here: mine comes after
. "$E2e\test_build.ps1"
$Proof = (New-Item -ItemType Directory -Force $Work).FullName
$Url = 'http://127.0.0.1:8765'
$app = "$env:ProgramFiles\Ritmelli"
$photo = @{}
$svc = New-Object -ComObject Schedule.Service
$svc.Connect()
$taken = 'Start-Server', 'Set-Hook', 'Get-RunState', 'Get-UpdateLog', 'Get-TaskErrors', 'Invoke-Task', 'Wait-Setup', 'Test-Settled'
$ast = [Management.Automation.Language.Parser]::ParseFile("$E2e\crossing.ps1", [ref]$null, [ref]$null)
$found = @($ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] }, $false) | Where-Object Name -in $taken)
if ($found.Count -ne $taken.Count) { throw "crossing.ps1 has only $($found.Name -join ', ')" }
foreach ($f in $found) { . ([scriptblock]::Create($f.Extent.Text.Replace('$PSScriptRoot', '$E2e'))) }

function Stop-Server {
  Stop-Process -Id ([int](Get-Content -LiteralPath "$Proof\server.pid")) -Force
  if (-not (Wait-Until 30 { -not (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue) })) { throw 'the server still listens' }
  'the server is off: nothing listens on 127.0.0.1:8765'
}

function Resume-Server {
  $python = uv run --project $root python -c 'import sys; print(sys._base_executable)'
  $argv = '-I', '-m', 'http.server', '8765', '--bind', '127.0.0.1', '--directory', "`"$Proof\served`""
  $server = Start-Process -FilePath $python -ArgumentList $argv -WindowStyle Hidden -PassThru
  Set-Content -LiteralPath "$Proof\server.pid" $server.Id
  if (-not (Wait-Until 30 { try { Invoke-WebRequest "$Url/latest/manifest.json" -UseBasicParsing -TimeoutSec 2 } catch { $null } })) { throw 'the server did not come back' }
  'the server is on'
}

function Show-State([string]$Since) {
  "estado.json: $(Get-RunState | ConvertTo-Json -Compress -Depth 12)"
  Get-UpdateLog $Since | ForEach-Object { "  log: $_" }
}

function Get-Product { (Get-Item -LiteralPath "$app\ritmelli.exe").VersionInfo.ProductVersion }

# A watcher that runs as SYSTEM too: the windows of a SYSTEM task are in a window station of their own
function Start-Watcher {
  $script:watch = (New-Item -ItemType Directory "$Proof\watch-$([guid]::NewGuid().ToString('N').Substring(0, 8))").FullName
  $python = uv run --project $root python -c 'import sys; print(sys._base_executable)'
  $action = New-ScheduledTaskAction -Execute $python -Argument "-I `"$root\proof\session0.py`" `"$watch`""
  $null = Register-ScheduledTask -TaskName 'Proof watcher' -Action $action -User 'NT AUTHORITY\SYSTEM' -RunLevel Highest -Force
  Start-ScheduledTask -TaskName 'Proof watcher'
  if (-not (Wait-Until 60 { Test-Path -LiteralPath "$watch\ready" })) { throw 'the watcher did not start' }
  Start-Sleep 1
  "the watcher runs as $(Get-Content -LiteralPath "$watch\ready")"
}

function Stop-Watcher {
  $null = New-Item -ItemType File -Force "$watch\stop"
  if (-not (Wait-Until 60 { Test-Path -LiteralPath "$watch\seen.json" })) { throw 'the watcher did not write what it saw' }
  Unregister-ScheduledTask -TaskName 'Proof watcher' -Confirm:$false
  Get-Content -LiteralPath "$watch\seen.json" -Raw -Encoding UTF8 | ConvertFrom-Json
}

# The task with a folder in the place of atualizador.log. The exe of the head ends by itself; the one of main stays.
function Test-Folder([bool]$Ends) {
  $data = "$app\atualizacao"
  $null = New-Item -ItemType Directory -Force $data
  if (Test-Path -LiteralPath "$data\atualizador.log" -PathType Leaf) { Move-Item -LiteralPath "$data\atualizador.log" "$data\kept.log" -Force }
  $null = New-Item -ItemType Directory -Force "$data\atualizador.log"
  "estado.json before: $(Get-RunState | ConvertTo-Json -Compress -Depth 12)"
  Start-Watcher | Out-Host
  $code = $null
  $clock = [Diagnostics.Stopwatch]::StartNew()
  try { $code = Invoke-Task $Tasks[0] 60 } catch { "$_" }
  "Ritmelli Atualiza, $([math]::Round($clock.Elapsed.TotalSeconds, 1)) s after it was asked for: code $(if ($null -eq $code) { 'none, it still runs' } else { $code })"
  Start-Sleep 2
  $left = @(Get-CimInstance Win32_Process -Filter "Name = 'ritmelli.exe'")
  foreach ($p in $left) { "  still there: pid $($p.ProcessId), session $($p.SessionId), $($p.CommandLine)" }
  $seen = Stop-Watcher
  "the watcher looked $($seen.looks) times at $($seen.places -join ', '); it could not open: $($seen.refused -join ', ')"
  "  windows there, of every process, at each look: $($seen.others | ConvertTo-Json -Compress)"
  "  errors: $($seen.errors | ConvertTo-Json -Compress)"
  $tried = @($seen.tried | Where-Object { $_.class -eq '#32770' })
  "  a dialog of its own, opened first to try the watcher: $(if ($tried) { "seen on $($tried[0].place), visible $($tried[0].visible), $($tried[0].texts -join ' / ')" } else { "NOT SEEN: $($seen.tried | ConvertTo-Json -Compress)" })"
  foreach ($p in $seen.processes) { "  ritmelli.exe pid $($p.pid), seen for $([math]::Round($p.last - $p.first, 2)) s" }
  $windows = @($seen.windows | Where-Object { $_ })
  "windows of ritmelli.exe, shown or hidden: $($windows.Count)"
  foreach ($w in $windows) {
    "  class $($w.class), visible $($w.visible), on $($w.place), at $($w.at) s"
    foreach ($line in ($w.texts -join "`n") -split "`n") { "  | $line" }
  }
  $dialogs = @($windows | Where-Object { $_.visible -or $_.class -eq '#32770' })
  if (-not $Ends) {
    $svc.GetFolder('\').GetTask($Tasks[0]).Stop(0)
    if (-not (Wait-Until 30 { -not (Get-Process ritmelli -ErrorAction SilentlyContinue) })) { throw 'the exe of main did not end with its task' }
  }
  $s = Get-RunState
  "estado.json: $($s | ConvertTo-Json -Compress -Depth 12)"
  if (-not @($seen.processes).Count) { throw 'the watcher saw no ritmelli.exe' }
  if (-not $s.erro -or $s.fault.where -ne 'round') { throw 'estado.json has no erro, or no fault of round' }
  if ($Ends -and ($code -ne 70 -or $left -or $dialogs)) { throw 'it did not end by itself with 70 and no window' }
  if (-not $Ends -and ($null -ne $code -or -not $left)) { throw 'the exe of main ended by itself' }
  if (-not $Ends -and -not $dialogs) { $script:blind = $true; 'BLIND: the exe of main stayed, and the watcher saw no dialog of it' }
}

$versions = if ($Main) { , '0.900.1' } else { '0.900.1', '0.900.2' }
$null = Get-Build "$From\build-0.900.1"
$testBuilds = @(foreach ($v in $versions) {
  $info, $file = Read-Build "$From\build-$v"
  if ($info.version -ne $v -or $info.commit -ne $Head) { throw "build-$v says $($info.version) of $($info.commit), not $Head" }
  "build $v of $($info.commit), channel $($info.channel)" | Out-Host
  [pscustomobject]@{ Version = $v; Dir = "$From\build-$v"; Info = $info; Setup = $file }
})
try {
  Start-Server
  # Set-Hook makes only the last key of its path
  New-Item -Path $RitmelliKey -Force | Out-Null
  Set-Hook "$Url/latest/manifest.json"
  "published: $((Invoke-WebRequest "$Url/latest/manifest.json" -UseBasicParsing).Content -replace '\s+', ' ')"
  Stop-Server
  Install $testBuilds[0].Setup 0 "$Proof\setup-0.900.1.log"
  "installed in silence: ritmelli.exe $(Get-Product), of the commit $(Get-Content "$app\_internal\commit.txt")"
  $gone = @(Get-TaskErrors)
  if ($gone) { throw ($gone -join '; ') }
  if ($Main) {
    '== the exe of main: a folder in the place of atualizador.log'
    Test-Folder $false
    'MAIN, FOLDER: OK'
    '== the exe of the head, installed over it: the same folder'
    $info, $file = Read-Build $Then
    if ($info.commit -ne $ThenHead) { throw "$Then is of $($info.commit), not $ThenHead" }
    Remove-Item -LiteralPath "$app\atualizacao\atualizador.log" -Recurse
    Remove-Item -LiteralPath "$app\atualizacao\estado.json"
    Install $file 0 "$Proof\setup-head.log"
    "installed over it: ritmelli.exe $(Get-Product), of the commit $(Get-Content "$app\_internal\commit.txt")"
    if ((Get-Content "$app\_internal\commit.txt" -Raw).Trim() -ne $ThenHead) { throw 'the installed exe is not of the head' }
    Test-Folder $true
    if ($blind) { throw 'the watcher is blind: it saw no dialog of the exe of main' }
    'HEAD, FOLDER: OK'
    $global:LASTEXITCODE = 0
    return
  }

  '== the server off'
  $at = 'off'
  $since = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
  $code = Invoke-Task $Tasks[0] 300
  "Ritmelli Atualiza exited with $code"
  Show-State $since
  $s = Get-RunState
  if ($code -ne 0 -or $s.estado -ne 'parado' -or -not $s.erro -or (Get-Product) -ne '0.900.1') { throw 'with the server off: not 0, parado and an erro' }
  'OFF: OK'

  '== the server on'
  $at = 'on'
  Resume-Server
  $since = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
  $code = Invoke-Task $Tasks[0] 600
  "Ritmelli Atualiza exited with $code"
  $copy = Wait-Setup '0.900.2'
  Show-State $since
  Select-String -LiteralPath $copy -Pattern 'Installation process succeeded', ' mic filter: ' | ForEach-Object { "  setup log: $($_.Line)" }
  "ritmelli.exe is $(Get-Product)"
  if ($code -ne 0 -or (Get-Product) -ne '0.900.2') { throw "the round that starts the setup exited with $code, and ritmelli.exe is $(Get-Product)" }
  'ON: OK'

  '== one more round'
  # it throws unless the round exits with 0, erro is gone, the types are those of idle.json and the log says previous install: done
  Test-Settled '0.900.2'
  $s = Get-RunState
  "estado.json: $($s | ConvertTo-Json -Compress -Depth 12)"
  if ($s.erro) { throw 'erro is still there' }
  $names = @($s.PSObject.Properties.Name)
  $gold = Get-Content -LiteralPath "$root\src\ritmelli\update\fixtures\state\idle.json" -Raw | ConvertFrom-Json
  $type = { param($v) if ($null -eq $v) { 'null' } else { $v.GetType().Name } }
  foreach ($p in $gold.PSObject.Properties) {
    $mine, $theirs = (& $type $s.($p.Name)), (& $type $p.Value)
    "  $($p.Name): $mine, idle.json $theirs"
    if ($names -notcontains $p.Name -or $mine -ne $theirs) { throw "$($p.Name) is not in the state with the type of idle.json" }
  }
  'SETTLED: OK'

  '== a folder in the place of atualizador.log'
  Test-Folder $true
  'FOLDER: OK'
  'ITEM 4: OK'
} catch {
  "FAILED at line $($_.InvocationInfo.ScriptLineNumber): $_"
  Get-ChildItem -LiteralPath $Proof -Filter '*.log' | ForEach-Object { "--- $($_.Name)"; Get-Content -LiteralPath $_.FullName -Tail 25 }
  if (Test-Path "$app\atualizacao") { Get-ChildItem "$app\atualizacao"; Get-Content "$app\atualizacao\atualizador.log" -Tail 40 -ErrorAction SilentlyContinue }
  throw
} finally {
  try { Stop-Server } catch { "the server: $_" }
  Remove-TestHook
}
exit 0
