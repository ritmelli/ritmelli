# A folder in the place of atualizador.log, in the installed exe of one commit: by the task, as SYSTEM, and by hand.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$File, [Parameter(Mandatory)][string]$Work)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$app = "$env:ProgramFiles\Ritmelli"
$data = "$app\atualizacao"
$svc = New-Object -ComObject Schedule.Service
$svc.Connect()
$null = New-Item -ItemType Directory -Force $Work
Set-TestHook
try {
  Install $File 0 "$Work\setup.log"
  "installed: ritmelli.exe $((Get-Item -LiteralPath "$app\ritmelli.exe").VersionInfo.ProductVersion) of $(Get-Content "$app\_internal\commit.txt")"
  $null = New-Item -ItemType Directory -Force "$data\atualizador.log"
  [IO.File]::WriteAllText("$data\estado.json", '{"estado": "parado"}')

  '== by the task'
  $clock = [Diagnostics.Stopwatch]::StartNew()
  $r = Invoke-Tool schtasks.exe /run, /tn, $Tasks[0]
  if ($r.Code) { throw "schtasks: $($r.Out)" }
  Start-Sleep 5
  $ended = Wait-Until 85 { $svc.GetFolder('\').GetTask($Tasks[0]).State -ne 4 }
  $t = $svc.GetFolder('\').GetTask($Tasks[0])
  "after $([int]$clock.Elapsed.TotalSeconds) s: ended $([bool]$ended), state $($t.State), last result $($t.LastTaskResult)"
  Get-CimInstance Win32_Process -Filter "Name = 'ritmelli.exe'" | ForEach-Object { "  runs: pid $($_.ProcessId), session $($_.SessionId), $($_.CommandLine)" }
  $s = Get-Content -LiteralPath "$data\estado.json" -Raw | ConvertFrom-Json
  "estado.json keys: $(@($s.PSObject.Properties.Name) -join ' '); where $($s.fault.where), type $($s.fault.fault.type)"
  $t.Stop(0)
  $null = Wait-Until 30 { -not (Get-Process ritmelli -ErrorAction SilentlyContinue) }

  '== by hand, in the session of the runner'
  $p = Start-Process "$app\ritmelli.exe" -ArgumentList '--atualizador' -PassThru
  $null = $p.Handle
  if ($p.WaitForExit(30000)) { "it exited with $($p.ExitCode)" }
  else {
    $p.Refresh()
    "it still runs after 30 s, with the window '$($p.MainWindowTitle)'"
    $p.Kill()
  }
} finally { Remove-TestHook }
exit 0
