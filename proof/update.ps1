# Item 8 of the card: the update from 0.900.1 to 0.900.2, two test builds of the head, whole. The server, the hook, the
# task and the last round are those of installer/e2e/crossing.ps1. Then the installed app opens and closes four times.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$From, [Parameter(Mandatory)][string]$Work)
. "$PSScriptRoot\common.ps1"
$root = (Resolve-Path "$PSScriptRoot\..").Path
$E2e = "$root\installer\e2e"
# common.ps1 dot-sources crossing_photo.ps1, whose param block leaves an empty $Proof here: mine comes after
$Proof = (New-Item -ItemType Directory -Force $Work).FullName
$Url = 'http://127.0.0.1:8765'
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
  Say 'the server is off: nothing listens on 127.0.0.1:8765'
}
function Resume-Server {
  $python = uv run --project $root python -c 'import sys; print(sys._base_executable)'
  $argv = '-I', '-m', 'http.server', '8765', '--bind', '127.0.0.1', '--directory', "`"$Proof\served`""
  $server = Start-Process -FilePath $python -ArgumentList $argv -WindowStyle Hidden -PassThru
  Set-Content -LiteralPath "$Proof\server.pid" $server.Id
  if (-not (Wait-Until 30 { try { Invoke-WebRequest "$Url/latest/manifest.json" -UseBasicParsing -TimeoutSec 2 } catch { $null } })) { throw 'the server did not come back' }
  Say 'the server is on'
}
function Show-State([string]$Since) {
  Write-Host "  estado.json: $(Get-RunState | ConvertTo-Json -Compress -Depth 12)"
  Get-UpdateLog $Since | ForEach-Object { Write-Host "  update log: $_" }
}
function Get-Product { (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion }

# the state and the log of the task and the result of the mic setup, wherever they are under the app folder: one of each
function Test-Place([string]$When) {
  $beside = (Get-Item -LiteralPath $exe).DirectoryName
  foreach ($each in @('atualizacao', 'estado.json'), @('atualizacao', 'atualizador.log'), @('microfone', 'result.json')) {
    $places = @(Get-ChildItem -LiteralPath $app -Recurse -Force -File | Where-Object Name -eq $each[1])
    Check "${When}: $($each[1]) is only in $($each[0]), next to ritmelli.exe: $($places.FullName -join ', ')" ($places.Count -eq 1 -and $places[0].DirectoryName -eq (Join-Path $beside $each[0]))
  }
}
function Read-Result([string]$When) {
  $text = Get-Content -LiteralPath "$app\microfone\result.json" -Raw
  Write-Host "  microfone\result.json ${When}: $text"
  $text | ConvertFrom-Json
}

# The exit code of the setup that the task started, from the log of Windows: the setup runs as SYSTEM.
function Get-SetupExit([int]$Id, [datetime]$Since) {
  foreach ($e in Get-WinEvent -FilterHashtable @{ LogName = 'Security'; Id = 4689; StartTime = $Since } -ErrorAction SilentlyContinue) {
    $d = @{}
    foreach ($x in ([xml]$e.ToXml()).Event.EventData.Data) { $d[$x.Name] = "$($x.'#text')".Trim() }
    if ([Convert]::ToInt32($d.ProcessId, 16) -eq $Id -and $d.ProcessName -like '*\Ritmelli-*-setup.exe') { return [pscustomobject]@{ User = $d.SubjectUserSid; Code = [Convert]::ToInt64($d.Status, 16) } }
  }
}

# What the two readers, and the one of the update task, tell of a setup or a mic setup that did not go well.
function Get-Aftermath {
  , @(Read-Told | Where-Object {
      ($_.kind -eq 'reason' -and ($_.code -like 'mic_setup.*' -or $_.code -like 'setup.*')) -or
      ($_.kind -eq 'fault' -and ($_.process -in 'mic_setup', 'mic_check', 'updater' -or $_.where -like 'aftermath.*')) })
}

$null = Get-Build "$From\build-0.900.1"
$testBuilds = @(foreach ($v in '0.900.1', '0.900.2') {
  $info, $file = Read-Build "$From\build-$v"
  if ($info.version -ne $v -or $info.commit -ne $Head) { throw "build-$v says $($info.version) of $($info.commit), not $Head" }
  $mine = 'ritmelli.machine.aftermath.mic_setup', 'ritmelli.machine.aftermath.setup_log'
  Say "build $v of $($info.commit), channel $($info.channel), with the two readers: $(@($mine | Where-Object { $_ -in $info.modules }).Count -eq 2)"
  [pscustomobject]@{ Version = $v; Dir = "$From\build-$v"; Info = $info; Setup = $file }
})
try {
  $r = Invoke-Tool auditpol.exe @('/set', '/subcategory:{0CCE922C-69AE-11D9-BED3-505054503030}', '/success:enable')
  Say "the audit of the end of each process: $($r.Code)"
  Start-Server
  # Set-Hook makes only the last key of its path
  New-Item -Path $RitmelliKey -Force | Out-Null
  Set-Hook "$Url/latest/manifest.json"
  Say "published: $((Invoke-WebRequest "$Url/latest/manifest.json" -UseBasicParsing).Content -replace '\s+', ' ')"
  Stop-Server
  Install $testBuilds[0].Setup 0 "$Proof\setup-0.900.1.log"
  Say "installed in silence: ritmelli.exe $(Get-Product), of the commit $(Get-Content "$app\_internal\commit.txt")"
  $gone = @(Get-TaskErrors)
  if ($gone) { throw ($gone -join '; ') }
  $first = Read-Result 'of the setup of 0.900.1'
  Check 'item 8: 0.900.1 is installed, and its mic setup went well' ((Get-Product) -eq '0.900.1' -and $first.version -eq '0.900.1' -and $first.ok -eq $true)

  Say '== the server off'
  $at = 'off'
  $since = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
  $code = Invoke-Task $Tasks[0] 300
  Show-State $since
  $s = Get-RunState
  Check "item 8, off: $($Tasks[0]) exited with $code" ($code -eq 0)
  Check "item 8, off: estado is $($s.estado), with an erro: $($s.erro)" ($s.estado -ceq 'parado' -and [bool]$s.erro)
  Check "item 8, off: ritmelli.exe is $(Get-Product)" ((Get-Product) -eq '0.900.1')

  Say '== the server on'
  $at = 'on'
  Resume-Server
  $began = Get-Date
  $since = $began.ToString('yyyy-MM-dd HH:mm:ss')
  $code = Invoke-Task $Tasks[0] 600
  # it throws unless the log has Installation process succeeded and mic filter: ok, and ritmelli.exe is 0.900.2
  $null = Wait-Setup '0.900.2'
  Show-State $since
  $s = Get-RunState
  $ended = Wait-Until 20 { Get-SetupExit $s.pid $began }
  $log = "$app\atualizacao\instalador-0.900.2.log"
  Get-Content -LiteralPath $log -Encoding UTF8 | Where-Object { $_ -match 'Log opened|protected folder: |voices: |mic filter|aparelhos: |Installation process|Log closed' } | ForEach-Object { Write-Host "  instalador-0.900.2.log: $_" }
  Check "item 8, on: $($Tasks[0]) exited with $code" ($code -eq 0)
  Check "item 8, on: the setup, pid $($s.pid), of the user $($ended.User), exited with $($ended.Code)" ($ended -and $ended.Code -eq 0)
  Check 'item 8, on: instalador-0.900.2.log says Installation process succeeded' ([bool](Select-String -LiteralPath $log -Pattern 'Installation process succeeded' -Quiet))
  Check 'item 8, on: instalador-0.900.2.log says mic filter: ok' ([bool](Select-String -LiteralPath $log -Pattern '   mic filter: ok$' -Quiet))
  Check "item 8, on: the log key of estado.json is exactly $($s.log)" ($s.log -is [string] -and $s.log -ceq 'instalador-0.900.2.log')
  Check "item 8, on: ritmelli.exe is $(Get-Product), of the commit $(Get-Content "$app\_internal\commit.txt")" ((Get-Product) -eq '0.900.2')
  $result = Read-Result 'of the setup of 0.900.2'
  Check "item 8, on: result.json has version $($result.version), ended $($result.ended), ok $($result.ok)" ($result.version -ceq '0.900.2' -and $result.ended -is [bool] -and $result.ended -and $result.ok -is [bool] -and $result.ok)
  Check 'item 8, on: it is of another mic setup than the one of 0.900.1' ($result.at -ne $first.at)
  Test-Place 'item 8, on'

  Say '== one more round'
  $at = 'settled'
  # it throws unless the round exits with 0, erro is gone, the types are those of idle.json and the log says previous install: done
  $lines = @(Test-Settled '0.900.2')
  $lines | ForEach-Object { Write-Host "  update log: $_" }
  $s = Get-RunState
  Write-Host "  estado.json: $($s | ConvertTo-Json -Compress -Depth 12)"
  $code = $svc.GetFolder('\').GetTask($Tasks[0]).LastTaskResult
  Check "item 8, settled: $($Tasks[0]) exited with $code, and ritmelli.exe is $(Get-Product)" ($code -eq 0 -and (Get-Product) -eq '0.900.2')
  Check 'item 8, settled: the update log says previous install: done (0.900.2)' ([bool]($lines | Where-Object { $_.Contains('previous install: done (0.900.2)') }))
  $names = @($s.PSObject.Properties.Name)
  Check "item 8, settled: erro is gone; the key is there: $($names -contains 'erro')" (-not $s.erro)
  $gold = Get-Content -LiteralPath "$root\src\ritmelli\update\fixtures\state\idle.json" -Raw | ConvertFrom-Json
  $type = { param($v) if ($null -eq $v) { 'null' } else { $v.GetType().Name } }
  foreach ($p in $gold.PSObject.Properties) {
    $mine, $theirs = (& $type $s.($p.Name)), (& $type $p.Value)
    Check "item 8, settled: $($p.Name) is $mine, idle.json $theirs" ($names -contains $p.Name -and $mine -eq $theirs)
  }
  Write-Host "  keys beyond idle.json: $(@($names | Where-Object { $_ -notin $gold.PSObject.Properties.Name }) -join ', ')"
  Test-Place 'item 8, settled'

  Set-Draft 'eight'
  $null = Invoke-Opening 'item 8, opening 1 of 0.900.2'
  $told = Get-Aftermath
  Show 'told' $told
  Check "item 8, opened: the readers told nothing: $($told.Count)" ($told.Count -eq 0)
  $kept = @{}
  Get-Content -LiteralPath $marks -Encoding UTF8 | Where-Object { $_ } | ForEach-Object { foreach ($p in ($_ | ConvertFrom-Json).PSObject.Properties) { $kept[$p.Name] = $p.Value } }
  Check 'item 8, opened: the bookmark of mic_setup is the SHA-256 of result.json, so it was read' ($kept['mic_setup'] -eq (Get-FileHash -LiteralPath "$app\microfone\result.json").Hash)
  $bytes = [IO.File]::ReadAllBytes($log)
  $length = [Array]::IndexOf($bytes, [byte]10) + 1
  $begin = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($bytes, 0, $length)) -replace '-'
  $mark = @($kept['setup_log'])
  Check "item 8, opened: the bookmark of setup_log is the SHA-256 of the first line of instalador-0.900.2.log and its end, $($mark[1]) of $($bytes.Length) bytes, so it was read" ($mark[0] -eq $begin -and $mark[1] -eq $bytes.Length)
  Show-Asyncio 'head, opening 1'
  for ($i = 2; $i -le 4 -or ($i -le 12 -and -not $script:asyncio); $i++) {
    $null = Invoke-Opening "item 8, opening $i of 0.900.2"
    Show-Asyncio "head, opening $i"
  }
  Check "item 8, opened $($i - 1) times: the readers told nothing: $((Get-Aftermath).Count)" ((Get-Aftermath).Count -eq 0)
} catch {
  Write-Host "FAILED at line $($_.InvocationInfo.ScriptLineNumber): $_"
  $script:bad += "$_"
  Get-ChildItem -LiteralPath $Proof -Filter '*.log' | ForEach-Object { Write-Host "--- $($_.Name)"; Get-Content -LiteralPath $_.FullName -Tail 25 | Out-Host }
  if (Test-Path "$app\atualizacao") { Get-ChildItem "$app\atualizacao" | Out-Host; Get-Content "$app\atualizacao\atualizador.log" -Tail 40 -ErrorAction SilentlyContinue | Out-Host }
} finally {
  # the hook stays: base.ps1 installs a test build over this one, and takes the hook out at its end
  try { Stop-Server } catch { Say "the server: $_" }
}
Complete-Proof 'ITEM 8'
