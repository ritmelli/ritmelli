# What items 2 and 8 share: 0.900.1 installed and 0.900.2 on a server of this PC. The server, the hook, the task and the
# round after a setup are the functions of installer/e2e/crossing.ps1. It needs $From, the two builds, and $Work, a new folder.
. "$PSScriptRoot\common.ps1"
$E2e = "$root\installer\e2e"
# common.ps1 leaves an empty $Proof here, from the param block of crossing_photo.ps1: mine comes after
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
}
function Resume-Server {
  $python = uv run --project $root python -c 'import sys; print(sys._base_executable)'
  $argv = '-I', '-m', 'http.server', '8765', '--bind', '127.0.0.1', '--directory', "`"$Proof\served`""
  $server = Start-Process -FilePath $python -ArgumentList $argv -WindowStyle Hidden -PassThru
  Set-Content -LiteralPath "$Proof\server.pid" $server.Id
  if (-not (Wait-Until 30 { try { Invoke-WebRequest "$Url/latest/manifest.json" -UseBasicParsing -TimeoutSec 2 } catch { $null } })) { throw 'the server did not come back' }
}
function Get-Product { (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion }

# One round of the update task, with what it left in its state and in its log.
function Invoke-Round([int]$Seconds) {
  $since = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
  $code = Invoke-Task $Tasks[0] $Seconds
  Say "$($Tasks[0]) exited with $code; estado.json: $(Get-RunState | ConvertTo-Json -Compress -Depth 12)"
  Get-UpdateLog $since | ForEach-Object { Write-Host "  update log: $_" }
  $code
}
# The exit code of the setup that the task started, from the log of Windows: the setup runs as SYSTEM.
function Get-SetupExit([int]$Id, [datetime]$Since) {
  foreach ($e in Get-WinEvent -FilterHashtable @{ LogName = 'Security'; Id = 4689; StartTime = $Since } -ErrorAction SilentlyContinue) {
    $d = @{}
    foreach ($x in ([xml]$e.ToXml()).Event.EventData.Data) { $d[$x.Name] = "$($x.'#text')".Trim() }
    if ([Convert]::ToInt32($d.ProcessId, 16) -eq $Id -and $d.ProcessName -like '*\Ritmelli-*-setup.exe') { return [pscustomobject]@{ User = $d.SubjectUserSid; Code = [Convert]::ToInt64($d.Status, 16) } }
  }
}
# The server goes off again at the end: each script turns it on when its round needs it.
function Install-First {
  Start-Server
  New-Item -Path $RitmelliKey -Force | Out-Null
  Set-Hook "$Url/latest/manifest.json"
  Stop-Server
  $r = Invoke-Tool auditpol.exe @('/set', '/subcategory:{0CCE922C-69AE-11D9-BED3-505054503030}', '/success:enable')
  if ($r.Code) { throw "auditpol: $($r.Out)" }
  Install $testBuilds[0].Setup 0 "$Proof\setup-0.900.1.log"
  Check "0.900.1 is installed: ritmelli.exe $(Get-Product), of the commit $(Get-Content "$app\_internal\commit.txt")" ((Get-Product) -eq '0.900.1')
}
function Show-Failure($Failed) {
  Write-Host "FAILED at line $($Failed.InvocationInfo.ScriptLineNumber): $Failed"
  $script:bad += "$Failed"
  Get-ChildItem "$Proof\*.log", "$app\atualizacao\*.log" -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "--- $($_.Name)"; Get-Content -LiteralPath $_.FullName -Tail 25 | Out-Host }
}

$null = Get-Build "$From\build-0.900.1"
$testBuilds = @(foreach ($v in '0.900.1', '0.900.2') {
  $info, $file = Read-Build "$From\build-$v"
  if ($info.version -ne $v -or $info.commit -ne $Head) { throw "build-$v says $($info.version) of $($info.commit), not $Head" }
  [pscustomobject]@{ Version = $v; Dir = "$From\build-$v"; Setup = $file }
})
