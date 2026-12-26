# The installed app of the head, opened on a draft data folder, and the update from 0.900.1 to 0.900.2, two test builds
# of the head, with the functions of installer/e2e/crossing.ps1.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$From, [Parameter(Mandatory)][string]$Work, [Parameter(Mandatory)][string]$Head)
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

# the state and the log of the task, wherever they are under the app folder: one of each, next to ritmelli.exe in atualizacao
function Show-Place {
  $next = Join-Path (Get-Item -LiteralPath "$app\ritmelli.exe").DirectoryName 'atualizacao'
  foreach ($name in 'estado.json', 'atualizador.log') {
    $places = @(Get-ChildItem -LiteralPath $app -Recurse -Force -File | Where-Object Name -eq $name)
    "  ${name}: $($places.FullName -join ', ')"
    if ($places.Count -ne 1 -or $places[0].DirectoryName -ne $next) { throw "$name is not only in $next" }
  }
}

. "$PSScriptRoot\app.ps1"

function Get-Product { (Get-Item -LiteralPath "$app\ritmelli.exe").VersionInfo.ProductVersion }

$null = Get-Build "$From\build-0.900.1"
$testBuilds = @(foreach ($v in '0.900.1', '0.900.2') {
  $info, $file = Read-Build "$From\build-$v"
  if ($info.version -ne $v -or $info.commit -ne $Head) { throw "build-$v says $($info.version) of $($info.commit), not $Head" }
  "build $v of $($info.commit), channel $($info.channel), has ritmelli.machine.aftermath.filter_state: $($info.modules -contains 'ritmelli.machine.aftermath.filter_state'), micfx.dll: $($info.filter.'micfx.dll' | ConvertTo-Json -Compress)" | Out-Host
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
  "the task: $($Tasks[0]), which runs $($svc.GetFolder('\').GetTask($Tasks[0]).Definition.Actions | ForEach-Object Path)"
  "the folder atualizacao before the first round: $(Test-Path -LiteralPath "$app\atualizacao")"

  '== item 3: the installed app'
  $wrong = @()
  try { Test-Installed $testBuilds[0].Info } catch { $wrong += "item 3: $_"; "ITEM 3 FAILED at line $($_.InvocationInfo.ScriptLineNumber): $_"; Show-Logs }

  '== item 4: the server off'
  $at = 'off'
  $since = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
  $code = Invoke-Task $Tasks[0] 300
  "$($Tasks[0]) exited with $code"
  Show-State $since
  $s = Get-RunState
  if ($code -ne 0 -or $s.estado -ne 'parado' -or -not $s.erro -or (Get-Product) -ne '0.900.1') { throw 'with the server off: not 0, parado and an erro' }
  "ritmelli.exe is $(Get-Product)"
  Show-Place
  'OFF: OK'

  '== the server on'
  $at = 'on'
  Resume-Server
  $since = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
  $code = Invoke-Task $Tasks[0] 600
  "$($Tasks[0]) exited with $code"
  $copy = Wait-Setup '0.900.2'
  Show-State $since
  Select-String -LiteralPath $copy -Pattern 'Installation process succeeded', ' mic filter: ' | ForEach-Object { "  setup log: $($_.Line)" }
  "ritmelli.exe is $(Get-Product)"
  if ($code -ne 0 -or (Get-Product) -ne '0.900.2') { throw "the round that starts the setup exited with $code, and ritmelli.exe is $(Get-Product)" }
  'ON: OK'

  '== one more round'
  # it throws unless the round exits with 0, erro is gone, the types are those of idle.json and the log says previous install: done
  Test-Settled '0.900.2' | ForEach-Object { "  log: $_" }
  "$($Tasks[0]) exited with $($svc.GetFolder('\').GetTask($Tasks[0]).LastTaskResult)"
  "ritmelli.exe is $(Get-Product)"
  Show-Place
  $s = Get-RunState
  "estado.json: $($s | ConvertTo-Json -Compress -Depth 12)"
  $names = @($s.PSObject.Properties.Name)
  if ($names -contains 'erro' -and $s.erro) { throw 'erro is still there' }
  "the key erro is there: $($names -contains 'erro')"
  $gold = Get-Content -LiteralPath "$root\src\ritmelli\update\fixtures\state\idle.json" -Raw | ConvertFrom-Json
  $type = { param($v) if ($null -eq $v) { 'null' } else { $v.GetType().Name } }
  foreach ($p in $gold.PSObject.Properties) {
    $mine, $theirs = (& $type $s.($p.Name)), (& $type $p.Value)
    "  $($p.Name): $mine, idle.json $theirs"
    if ($names -notcontains $p.Name -or $mine -ne $theirs) { throw "$($p.Name) is not in the state with the type of idle.json" }
  }
  "keys beyond idle.json: $(@($names | Where-Object { $_ -notin $gold.PSObject.Properties.Name }) -join ', ')"
  'SETTLED: OK'
  'THE UPDATE: OK'

  '== beyond the card: the app after the update'
  try { Test-Updated $testBuilds[0].Info $testBuilds[1].Info } catch { $wrong += "after the update: $_"; "AFTER THE UPDATE FAILED at line $($_.InvocationInfo.ScriptLineNumber): $_"; Show-Logs }
  '== beyond the card: microphones planted in the registry of Windows'
  try { Test-Planted $testBuilds[0].Info } catch { "PLANTED FAILED at line $($_.InvocationInfo.ScriptLineNumber): $_"; Show-Logs }
  if ($wrong) { throw ($wrong -join '; ') }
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
