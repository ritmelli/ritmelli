# Item 2 of the card: 0.900.1 is installed, one file of vozes is damaged and github.com is cut in the hosts file. The task
# Ritmelli Atualiza starts the setup of 0.900.2, which exits with 1, and the app opens. The server, the hook and the task
# are those of installer/e2e/crossing.ps1.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$From, [Parameter(Mandatory)][string]$Work)
. "$PSScriptRoot\common.ps1"
$root = (Resolve-Path "$PSScriptRoot\..").Path
$E2e = "$root\installer\e2e"
$Proof = (New-Item -ItemType Directory -Force $Work).FullName
$Url = 'http://127.0.0.1:8765'
$svc = New-Object -ComObject Schedule.Service
$svc.Connect()
$taken = 'Start-Server', 'Set-Hook', 'Get-RunState', 'Get-UpdateLog', 'Invoke-Task'
$ast = [Management.Automation.Language.Parser]::ParseFile("$E2e\crossing.ps1", [ref]$null, [ref]$null)
$found = @($ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] }, $false) | Where-Object Name -in $taken)
if ($found.Count -ne $taken.Count) { throw "crossing.ps1 has only $($found.Name -join ', ')" }
foreach ($f in $found) { . ([scriptblock]::Create($f.Extent.Text.Replace('$PSScriptRoot', '$E2e'))) }

function Stop-Server {
  Stop-Process -Id ([int](Get-Content -LiteralPath "$Proof\server.pid")) -Force
  if (-not (Wait-Until 30 { -not (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue) })) { throw 'the server still listens' }
  Say 'the server of the manifests is off'
}
function Resume-Server {
  $python = uv run --project $root python -c 'import sys; print(sys._base_executable)'
  $server = Start-Process -FilePath $python -ArgumentList '-I', '-m', 'http.server', '8765', '--bind', '127.0.0.1', '--directory', "`"$Proof\served`"" -WindowStyle Hidden -PassThru
  Set-Content -LiteralPath "$Proof\server.pid" $server.Id
  if (-not (Wait-Until 30 { try { Invoke-WebRequest "$Url/latest/manifest.json" -UseBasicParsing -TimeoutSec 2 } catch { $null } })) { throw 'the server did not come back' }
  Say 'the server of the manifests is on'
}
function Get-Product { (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion }
function Get-Addresses { try { @([Net.Dns]::GetHostAddresses('github.com') | ForEach-Object { "$_" }) } catch { @("none: $($_.Exception.InnerException.Message)") } }

# The exit code of the setup that the task started, from the log of Windows: the setup runs as SYSTEM.
function Get-SetupExit([int]$Id, [datetime]$Since) {
  foreach ($e in Get-WinEvent -FilterHashtable @{ LogName = 'Security'; Id = 4689; StartTime = $Since } -ErrorAction SilentlyContinue) {
    $d = @{}
    foreach ($x in ([xml]$e.ToXml()).Event.EventData.Data) { $d[$x.Name] = "$($x.'#text')".Trim() }
    if ([Convert]::ToInt32($d.ProcessId, 16) -eq $Id -and $d.ProcessName -like '*\Ritmelli-*-setup.exe') { return [pscustomobject]@{ Name = $d.ProcessName; User = $d.SubjectUserSid; Code = [Convert]::ToInt64($d.Status, 16) } }
  }
}

# One round of the update task that starts the setup of 0.900.2, to the end of that setup.
function Invoke-Round([string]$What) {
  Resume-Server
  $since = Get-Date
  $stamp = $since.ToString('yyyy-MM-dd HH:mm:ss')
  $code = Invoke-Task $Tasks[0] 600
  $s = Get-RunState
  Say "$($Tasks[0]) exited with $code; estado.json: $($s | ConvertTo-Json -Compress -Depth 12)"
  Get-UpdateLog $stamp | ForEach-Object { Write-Host "  update log: $_" }
  Check "${What}: the task started the setup of 0.900.2" ($code -eq 0 -and $s.estado -eq 'instalando' -and $s.versao -eq '0.900.2' -and $s.log -eq 'instalador-0.900.2.log')
  if (-not (Wait-Until 600 { -not (Get-Process -Id $s.pid -ErrorAction SilentlyContinue) })) { throw 'the setup still runs after 10 min' }
  $ended = Wait-Until 20 { Get-SetupExit $s.pid $since }
  Check "${What}: $(Split-Path "$($ended.Name)" -Leaf), pid $($s.pid), of the user $($ended.User), exited with $($ended.Code)" ($ended -and $ended.Code -eq 1)
  Stop-Server
  $text = @(Get-Content -LiteralPath "$app\atualizacao\$($s.log)" -Encoding UTF8)
  $text | Where-Object { $_ -match 'voices: |protected folder: |mic filter|Log opened|Installation process' } | ForEach-Object { Write-Host "  setup log: $_" }
  Check "${What}: its log says that the voices did not download, and ritmelli.exe is still $(Get-Product)" ([bool]($text -match '   voices: not downloaded: ') -and (Get-Product) -eq '0.900.1')
  ($text -match '   voices: not downloaded: ')[0] -replace '^.*?   voices: not downloaded: '
}

$hosts = "$env:SystemRoot\System32\drivers\etc\hosts"
$null = Get-Build "$From\build-0.900.1"
$testBuilds = @(foreach ($v in '0.900.1', '0.900.2') {
  $info, $file = Read-Build "$From\build-$v"
  if ($info.version -ne $v -or $info.commit -ne $Head) { throw "build-$v says $($info.version) of $($info.commit), not $Head" }
  $mine = 'ritmelli.machine.aftermath.mic_setup', 'ritmelli.machine.aftermath.setup_log'
  Say "build $v of $($info.commit), channel $($info.channel), with the two readers: $(@($mine | Where-Object { $_ -in $info.modules }).Count -eq 2)"
  [pscustomobject]@{ Version = $v; Dir = "$From\build-$v"; Info = $info; Setup = $file }
})
$cut = $false
try {
  Start-Server
  New-Item -Path $RitmelliKey -Force | Out-Null
  Set-Hook "$Url/latest/manifest.json"
  Stop-Server
  Install $testBuilds[0].Setup 0 "$Proof\setup-0.900.1.log"
  Say "installed ritmelli.exe $(Get-Product), of the commit $(Get-Content "$app\_internal\commit.txt")"
  Check 'item 2: 0.900.1 is installed' ((Get-Product) -eq '0.900.1')

  $voice = Get-ChildItem -LiteralPath "$app\vozes" -Recurse -File | Sort-Object Length | Select-Object -Last 1
  $before = (Get-FileHash -LiteralPath $voice.FullName).Hash
  $file = [IO.File]::Open($voice.FullName, 'Open', 'ReadWrite')
  try { $null = $file.Seek(1000, 'Begin'); $byte = $file.ReadByte(); $null = $file.Seek(1000, 'Begin'); $file.WriteByte($byte -bxor 255) } finally { $file.Close() }
  Say "damaged one byte of $($voice.Name), $($voice.Length) bytes: $before is now $((Get-FileHash -LiteralPath $voice.FullName).Hash)"

  $original = [IO.File]::ReadAllBytes($hosts)
  $hash = (Get-FileHash -LiteralPath $hosts).Hash
  [IO.File]::WriteAllBytes("$Proof\hosts.before", $original)
  Say "hosts before: $($original.Length) bytes, SHA-256 $hash; github.com is $(Get-Addresses)"
  $line = '127.0.0.1 github.com'
  $cut = $true
  Say "the line that goes in, and comes out at the end: $line"
  [IO.File]::WriteAllBytes($hosts, $original + [Text.Encoding]::ASCII.GetBytes("`r`n$line`r`n"))
  $null = Invoke-Tool ipconfig.exe @('/flushdns')
  Check "item 2: github.com is cut: $(Get-Addresses)" ("$(Get-Addresses)" -eq '127.0.0.1')

  $r = Invoke-Tool auditpol.exe @('/set', '/subcategory:{0CCE922C-69AE-11D9-BED3-505054503030}', '/success:enable')
  Say "the audit of the end of each process: $($r.Code)"
  $reason = Invoke-Round 'item 2'
  Say "the text of the error: $reason"

  $words = @($reason) + @($reason -split '\s+' | ForEach-Object { $_.Trim('.,:;()"''') } | Where-Object { $_.Length -ge 4 -and $_ -match '[\d./\\:_-]' }) + @('github', 'voices-', 'vozes', 'instalador')
  $parts = $reason -split '\s+'
  for ($i = 0; $i + 2 -lt $parts.Count; $i++) { $words += $parts[$i..($i + 2)] -join ' ' }
  Set-Draft 'two'
  $null = Invoke-Opening 'item 2, the first opening'
  $told = Get-Reasons 'setup.*'
  Show 'told' $told
  Check "item 2: one $($told[0].code), with no number" ($told.Count -eq 1 -and $told[0].code -eq 'setup.voices_not_downloaded' -and -not @($told[0].numbers.PSObject.Properties).Count)
  Check 'item 2: the mic setup of 0.900.1 went well and tells nothing' ((Get-Reasons 'mic_setup.*').Count -eq 0)
  Test-Private 'item 2' $words
  $null = Invoke-Opening 'item 2, the second opening'
  Check 'item 2: the second opening added none' ((Get-Reasons 'setup.*').Count -eq 1)

  $first = (Get-Content -LiteralPath "$app\atualizacao\instalador-0.900.2.log" -Encoding UTF8 -TotalCount 1)
  $null = Invoke-Round 'beyond the card, a second setup of the same version'
  $again = (Get-Content -LiteralPath "$app\atualizacao\instalador-0.900.2.log" -Encoding UTF8 -TotalCount 1)
  Check 'beyond the card: the second setup wrote the same log again' ($first -cne $again)
  $null = Invoke-Opening 'beyond the card, the opening after the second setup'
  Check "beyond the card: the second setup is told too: $((Get-Reasons 'setup.*').Count) in all" ((Get-Reasons 'setup.voices_not_downloaded').Count -eq 2 -and (Get-Reasons 'setup.*').Count -eq 2)
  Test-Private 'beyond the card' $words
} catch {
  Write-Host "FAILED at line $($_.InvocationInfo.ScriptLineNumber): $_"
  $script:bad += "$_"
  if (Test-Path "$app\atualizacao") { Get-ChildItem "$app\atualizacao" | Out-Host; Get-Content "$app\atualizacao\atualizador.log" -Tail 40 -ErrorAction SilentlyContinue | Out-Host }
} finally {
  if ($cut) {
    [IO.File]::WriteAllBytes($hosts, $original)
    $null = Invoke-Tool ipconfig.exe @('/flushdns')
    $back = (Get-FileHash -LiteralPath $hosts).Hash
    Check "item 2: hosts is back: $((Get-Item -LiteralPath $hosts).Length) bytes, SHA-256 $back; github.com is $(Get-Addresses)" ($back -eq $hash -and "$(Get-Addresses)" -notmatch '127\.0\.0\.1|none')
  } else { Say 'the hosts file was not touched' }
  try { Stop-Server } catch { Say 'the server was off already' }
  Remove-TestHook
}
Complete-Proof 'ITEM 2'
