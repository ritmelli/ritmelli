# Item 6: the update of 0.900.1 to 0.900.2, two test builds of one head, with the functions of installer/e2e/crossing.ps1.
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

# What the mic setup of the last setup left, which the app will read
function Show-Result([string]$Version) {
  $text = [IO.File]::ReadAllText("$app\microfone\result.json")
  "microfone\result.json: $text"
  $r = $text | ConvertFrom-Json
  if ($r.version -ne $Version -or $r.by_task -or -not $r.ended -or -not $r.ok) { throw "the result is not of a good setup of $Version" }
}

function Show-State([string]$Since) {
  "estado.json: $(Get-RunState | ConvertTo-Json -Compress)"
  Get-UpdateLog $Since | ForEach-Object { "  log: $_" }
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
  Show-Result '0.900.1'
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
  Show-Result '0.900.2'
  'ON: OK'

  '== one more run'
  Test-Settled '0.900.2'
  $s = Get-RunState
  "estado.json: $($s | ConvertTo-Json -Compress)"
  if ($s.PSObject.Properties.Name -contains 'erro') { throw 'the key erro is still there' }
  $gold = Get-Content -LiteralPath "$root\src\ritmelli\update\fixtures\state\idle.json" -Raw | ConvertFrom-Json
  $type = { param($v) if ($null -eq $v) { 'null' } else { $v.GetType().Name } }
  foreach ($p in $gold.PSObject.Properties) { "  $($p.Name): $(& $type $s.($p.Name)), idle.json $(& $type $p.Value)" }
  $keys = @($s.PSObject.Properties.Name | Sort-Object) -join ' '
  $want = @($gold.PSObject.Properties.Name | Sort-Object) -join ' '
  "keys: $keys"
  "the same keys as idle.json: $($keys -eq $want)"
  'SETTLED: OK'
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
