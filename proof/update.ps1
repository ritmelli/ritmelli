# Item 8: the update of 0.900.1 to 0.900.2, two test builds of one head, with the functions of installer/e2e/crossing.ps1.
# Then item 5 in the installed exe, which the card does not ask for: what it says cannot change the result of item 8.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$From, [Parameter(Mandatory)][string]$Work, [Parameter(Mandatory)][string]$Head)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..").Path
$E2e = "$root\installer\e2e"
# it dot-sources crossing_photo.ps1, whose param block leaves an empty $Proof and $Setup here: mine come after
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

function Show-Fault($Fault) {
  foreach ($e in @($Fault.fault) + @($Fault.fault.causes)) {
    "  $($e.type): $(@($e.frames | ForEach-Object { "$($_.file):$($_.line) $($_.function)$(if ($_.ours) { ' (ours)' })" }) -join ' > ')"
  }
  "  where $($Fault.where), numbers $($Fault.fault.numbers | ConvertTo-Json -Compress)"
  $text = $Fault | ConvertTo-Json -Compress -Depth 12
  $said = @('127.0.0.1', 'Program Files', 'atualizacao', $env:COMPUTERNAME, 'WinError' | Where-Object { $text.Contains($_) })
  if ($said) { throw "the fault says $($said -join ', ')" }
  '  the fault holds no address, no folder and no text of the error'
}

$null = Get-Build "$From\build-0.900.1"
$testBuilds = foreach ($v in '0.900.1', '0.900.2') {
  $info, $file = Read-Build "$From\build-$v"
  if ($info.version -ne $v -or $info.commit -ne $Head) { throw "build-$v says $($info.version) of $($info.commit), not $Head" }
  "build $v of $($info.commit), channel $($info.channel), setup $($info.artifacts."Ritmelli-$v-setup.exe".sha256)" | Out-Host
  [pscustomobject]@{ Version = $v; Dir = "$From\build-$v"; Info = $info; Setup = $file }
}
try {
  Start-Server
  # Set-Hook makes only the last key of its path
  New-Item -Path $RitmelliKey -Force | Out-Null
  Set-Hook "$Url/latest/manifest.json"
  "the hook: Manifesto $Url/latest/manifest.json, Chave $public, SoHttps 0"
  "published: $((Invoke-WebRequest "$Url/latest/manifest.json" -UseBasicParsing).Content -replace '\s+', ' ')"
  Stop-Server

  Install $testBuilds[0].Setup 0 "$Proof\setup-0.900.1.log"
  "installed in silence: ritmelli.exe $((Get-Item -LiteralPath "$app\ritmelli.exe").VersionInfo.ProductVersion)"
  $gone = @(Get-TaskErrors)
  if ($gone) { throw ($gone -join '; ') }

  '== the server off'
  $at = 'off'
  $since = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
  $code = Invoke-Task $Tasks[0] 300
  "Ritmelli Atualiza exited with $code"
  Show-State $since
  $s = Get-RunState
  if ($code -ne 0 -or $s.estado -ne 'parado' -or -not $s.erro) { throw 'with the server off: not 0, parado and an erro' }
  if ($s.fault.where -ne 'check') { throw "with the server off, where is '$($s.fault.where)'" }
  Show-Fault $s.fault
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
  "ritmelli.exe is $((Get-Item -LiteralPath "$app\ritmelli.exe").VersionInfo.ProductVersion)"
  if ($code -ne 0) { throw "the round that starts the setup exited with $code" }
  'ON: OK'

  '== one more round'
  Test-Settled '0.900.2'
  $s = Get-RunState
  "estado.json: $($s | ConvertTo-Json -Compress -Depth 12)"
  $names = @($s.PSObject.Properties.Name)
  foreach ($key in 'erro', 'fault') { if ($names -contains $key) { throw "the key $key is still there" } }
  'neither erro nor fault is a key of the state'
  $gold = Get-Content -LiteralPath "$root\src\ritmelli\update\fixtures\state\idle.json" -Raw | ConvertFrom-Json
  $type = { param($v) if ($null -eq $v) { 'null' } else { $v.GetType().Name } }
  foreach ($p in $gold.PSObject.Properties) {
    $mine, $theirs = (& $type $s.($p.Name)), (& $type $p.Value)
    "  $($p.Name): $mine, idle.json $theirs"
    if ($names -notcontains $p.Name -or $mine -ne $theirs) { throw "$($p.Name) is not in the state with the type of idle.json" }
  }
  "keys: $(@($names | Sort-Object) -join ' ')"
  "the same keys as idle.json: $((@($names | Sort-Object) -join ' ') -eq (@($gold.PSObject.Properties.Name | Sort-Object) -join ' '))"
  'SETTLED: OK'
  'ITEM 8: OK'

  '== beyond the card: a folder in the place of atualizador.log, in the installed exe'
  try {
    $data = "$app\atualizacao"
    Move-Item -LiteralPath "$data\atualizador.log" "$data\kept.log"
    $null = New-Item -ItemType Directory "$data\atualizador.log"
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-Tool schtasks.exe /run, /tn, $Tasks[0]
    if ($r.Code) { throw "schtasks: $($r.Out)" }
    if (-not (Wait-Until 60 { (Get-RunState).fault })) { throw 'no fault in 60 s' }
    "the state has a fault after $([int]$clock.Elapsed.TotalSeconds) s"
    $s = Get-RunState
    "estado.json: $($s | ConvertTo-Json -Compress -Depth 12)"
    Show-Fault $s.fault
    $task = Wait-Until 60 { $t = $svc.GetFolder('\').GetTask($Tasks[0]); if ($t.State -ne 4) { $t } }
    if ($task) { "the task ended, with the code $($task.LastTaskResult)" }
    else {
      'the task still runs 60 s after the state was written:'
      Get-CimInstance Win32_Process -Filter "Name = 'ritmelli.exe'" | ForEach-Object { "  pid $($_.ProcessId), session $($_.SessionId), $($_.CommandLine)" }
      $svc.GetFolder('\').GetTask($Tasks[0]).Stop(0)
    }
  } catch { "BEYOND THE CARD, not as expected: $_" }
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
