# Item 4: the update from 0.900.1 to 0.900.2, two test builds of the head in $Work, with the functions of installer/e2e/crossing.ps1.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Work, [Parameter(Mandatory)][string]$Head)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..").Path
$E2e = "$root\installer\e2e"
. "$E2e\test_build.ps1"
$Proof = (New-Item -ItemType Directory -Force "$Work\round").FullName
$Url, $app, $photo = 'http://127.0.0.1:8765', "$env:ProgramFiles\Ritmelli", @{}
$svc = New-Object -ComObject Schedule.Service
$svc.Connect()
$taken = 'Start-Server', 'Set-Hook', 'Get-RunState', 'Get-UpdateLog', 'Get-TaskErrors', 'Invoke-Task', 'Wait-Setup', 'Test-Settled'
$ast = [Management.Automation.Language.Parser]::ParseFile("$E2e\crossing.ps1", [ref]$null, [ref]$null)
foreach ($f in $ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] }, $false) | Where-Object Name -in $taken) {
  . ([scriptblock]::Create($f.Extent.Text.Replace('$PSScriptRoot', '$E2e')))
}

function Stop-Server {
  Stop-Process -Id ([int](Get-Content "$Proof\server.pid")) -Force
  if (-not (Wait-Until 30 { -not (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue) })) { throw 'the server still listens' }
}

function Resume-Server {
  $python = uv run --project $root python -c 'import sys; print(sys._base_executable)'
  $server = Start-Process $python -ArgumentList '-I', '-m', 'http.server', '8765', '--bind', '127.0.0.1', '--directory', "`"$Proof\served`"" -WindowStyle Hidden -PassThru
  Set-Content "$Proof\server.pid" $server.Id
  if (-not (Wait-Until 30 { try { Invoke-WebRequest "$Url/latest/manifest.json" -UseBasicParsing -TimeoutSec 2 } catch { $null } })) { throw 'the server did not come back' }
}

function Get-Product { (Get-Item -LiteralPath "$app\ritmelli.exe").VersionInfo.ProductVersion }

# One round of the update task, with what it leaves in estado.json and in its log.
function Start-Round([string]$Step, [int]$Seconds) {
  $script:at, $since = $Step, (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
  "== the server $Step"
  $script:code = Invoke-Task $Tasks[0] $Seconds
  if ($Step -eq 'on') { $copy = Wait-Setup '0.900.2'; "  setup log: $((Select-String $copy -Pattern 'Installation process succeeded').Line)" }
  "$($Tasks[0]) exited with $code, and ritmelli.exe is $(Get-Product)"
  "estado.json: $(Get-RunState | ConvertTo-Json -Compress -Depth 9)"
  Get-UpdateLog $since | ForEach-Object { "  log: $_" }
}

$null = Get-Build "$Work\build-0.900.1"
$testBuilds = @(foreach ($v in '0.900.1', '0.900.2') {
  $info, $file = Read-Build "$Work\build-$v"
  if ($info.version -ne $v -or $info.commit -ne $Head) { throw "build-$v says $($info.version) of $($info.commit), not $Head" }
  Write-Host "build $v of $($info.commit), with the watch of the jobs: $($info.modules -contains 'ritmelli.machine.watch.jobs')"
  [pscustomobject]@{ Version = $v; Dir = "$Work\build-$v"; Info = $info; Setup = $file }
})
try {
  Start-Server
  # Set-Hook makes only the last key of its path
  $null = New-Item -Path $RitmelliKey -Force
  Set-Hook "$Url/latest/manifest.json"
  Stop-Server
  Install $testBuilds[0].Setup 0 "$Proof\setup-0.900.1.log"
  "installed: ritmelli.exe $(Get-Product)"

  Start-Round 'off' 300
  $s = Get-RunState
  if ($code -ne 0 -or $s.estado -ne 'parado' -or -not $s.erro -or (Get-Product) -ne '0.900.1') { throw 'with the server off: not 0, parado and an erro' }

  Resume-Server
  Start-Round 'on' 600
  if ($code -ne 0 -or (Get-Product) -ne '0.900.2') { throw 'with the server on: not 0 and 0.900.2' }

  # it throws unless the round exits with 0, erro is gone, each key has the type it has in idle.json, and the log says "previous install: done"
  '== one more round'
  Test-Settled '0.900.2' | ForEach-Object { "  log: $_" }
  $s = Get-RunState
  "estado.json: $($s | ConvertTo-Json -Compress -Depth 9)"
  $gold = Get-Content "$root\src\ritmelli\update\fixtures\state\idle.json" -Raw | ConvertFrom-Json
  $keys, $known = @($s.PSObject.Properties.Name), @($gold.PSObject.Properties.Name)
  "$($keys.Count) keys, $($known.Count) in idle.json, and those in one alone: $((Compare-Object $keys $known).InputObject -join ', ')"
  'ITEM 4: OK'
} catch {
  "ITEM 4: WRONG at line $($_.InvocationInfo.ScriptLineNumber): $_"
  Get-Content "$app\atualizacao\atualizador.log" -Tail 40 -ErrorAction SilentlyContinue
  exit 1
} finally {
  try { Stop-Server } catch { "the server: $_" }
  Remove-TestHook
}
exit 0
