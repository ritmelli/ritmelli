# Item 3: the installed app on a Windows runner, once for each value of PROOF_PLANT, read in run.err.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$info, $package = Get-Build $Build
$pc = 'http://127.0.0.1:8799'
$bad = @()

Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
public static class Seen {
  delegate bool Each(IntPtr window, IntPtr given);
  [DllImport("user32.dll")] static extern bool EnumWindows(Each each, IntPtr given);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent, Each each, IntPtr given);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr window, StringBuilder text, int most);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessageTimeout(IntPtr window, uint message, IntPtr most, StringBuilder text, uint flags, uint ms, out IntPtr result);
  static string Text(IntPtr window) {
    var text = new StringBuilder(2000); IntPtr result;
    SendMessageTimeout(window, 0x0D, (IntPtr)2000, text, 2, 2000, out result);
    var kind = new StringBuilder(200); GetClassName(window, kind, 200);
    return "[" + kind + "] '" + text + "'";
  }
  public static string[] Of(uint process) {
    var found = new List<string>();
    EnumWindows((window, _) => {
      uint owner; GetWindowThreadProcessId(window, out owner);
      if (owner == process && IsWindowVisible(window)) {
        found.Add("window " + Text(window));
        EnumChildWindows(window, (child, __) => { found.Add("  child " + Text(child)); return true; }, IntPtr.Zero);
      }
      return true;
    }, IntPtr.Zero);
    return found.ToArray();
  }
}
'@

function Read-Faults([string]$File) {
  @(Get-Content -LiteralPath $File -Encoding UTF8 -ErrorAction SilentlyContinue | ForEach-Object { if ($_ -match '^\S+ fault (\{.*\})$') { $Matches[1] } })
}

function Invoke-Mode([string]$Mode) {
  Write-Host "`n======== PROOF_PLANT=$Mode"
  $since = Get-Date
  $draft = Join-Path $env:RUNNER_TEMP "draft-$Mode"
  $data = (New-Item -ItemType Directory -Force "$draft\local").FullName
  $cache = (New-Item -ItemType Directory -Force "$draft\cache").FullName
  $before = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  try {
    $env:LOCALAPPDATA, $env:XDG_CACHE_HOME, $env:PROOF_PLANT = $data, $cache, $Mode
    $p = Start-Process -FilePath $exe -WorkingDirectory $app -PassThru
    $null = $p.Handle
  } finally {
    $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $before
    Remove-Item Env:PROOF_PLANT
  }
  $err = "$data\Ritmelli\logs\run.err"
  $listens = Wait-Until 90 { $p.HasExited -or (Get-Listeners '127.0.0.1') }
  $shows = Wait-Until 60 { $p.Refresh(); $p.HasExited -or $p.MainWindowTitle }
  Start-Sleep 15
  $p.Refresh()
  Write-Host "exited: $($p.HasExited); listens: $([bool]$listens); main window: '$(if (-not $p.HasExited) { $p.MainWindowTitle })'; responding: $(if (-not $p.HasExited) { $p.Responding })"
  if (-not $p.HasExited) {
    [Seen]::Of([uint32]$p.Id) | Select-Object -First 30 | ForEach-Object { Write-Host "  $_" }
    $focus = Invoke-Tool curl.exe @('-s', '-m', '10', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")
    Write-Host "focus_window: curl $($focus.Code) $($focus.Out)"
  }
  if ($Mode -eq 'closed') {
    python "$PSScriptRoot\cut.py" 8799 | Write-Host
    if ($LASTEXITCODE -ne 0) { throw "cut.py exited with $LASTEXITCODE" }
    Start-Sleep 5
    $after = Invoke-Tool curl.exe @('-s', '-m', '10', '-o', 'NUL', '-w', '%{http_code}', "$pc/api/contract")
    Write-Host "after the closed connections, /api/contract answers $($after.Out)"
  }
  if (-not $p.HasExited) {
    try { $null = Send-Command $pc 'shutdown' -Timeout 10 } catch { Write-Host "shutdown: $_" }
    if (-not $p.WaitForExit(30000)) {
      Write-Host 'the app did not exit in 30 s after shutdown: ended by force'
      Stop-Process -Id $p.Id -Force
      $null = $p.WaitForExit(10000)
    }
  }
  Write-Host "exit code: $($p.ExitCode)"
  Get-Process ritmelli, msedgewebview2 -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep 3
  Write-Host '--- run.err'
  Get-Content -LiteralPath $err -Encoding UTF8 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_ }
  Write-Host '--- run.log'
  Get-Content -LiteralPath "$data\Ritmelli\logs\run.log" -Encoding UTF8 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_ }
  $events = @(Get-WinEvent -FilterHashtable @{ LogName = 'Application'; StartTime = $since } -ErrorAction SilentlyContinue |
    Where-Object { $_.ProviderName -in '.NET Runtime', 'Application Error', 'Windows Error Reporting' })
  Write-Host "--- lines of the Windows event log about a crash: $($events.Count)"
  $events | ForEach-Object { Write-Host "$($_.ProviderName): $($_.Message.Substring(0, [math]::Min(600, $_.Message.Length)))" }
  $lines = Read-Faults $err
  $stacks = @(Select-String -LiteralPath $err -Pattern 'ZeroDivisionError: Nome Secreto' -ErrorAction SilentlyContinue).Count
  [pscustomobject]@{ Mode = $Mode; Lines = $lines; Faults = @($lines | ForEach-Object { $_ | ConvertFrom-Json }); Stacks = $stacks }
}

Set-TestHook
try {
  Install $package 0 "$env:RUNNER_TEMP\install.log"
  $app = (Get-ItemProperty -LiteralPath $Is1).InstallLocation.TrimEnd('\')
  $exe = Join-Path $app 'ritmelli.exe'
  "installed $((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion) in $app"

  $none = Invoke-Mode 'none'
  "SUMMARY none: $($none.Faults.Count) faults, $($none.Stacks) planted stacks in run.err"

  $shown = Invoke-Mode 'shown'
  $mine = @($shown.Faults | Where-Object { $_.fault.type -eq 'ZeroDivisionError' })
  foreach ($f in $mine) { "SUMMARY shown: a fault in $($f.where), opens $($f.opens), last line in $($f.fault.frames[-1].file) $($f.fault.frames[-1].function); planted stacks in run.err: $($shown.Stacks)" }
  if ($mine.Count -ne 1 -or $mine[0].where -ne 'pywebview' -or $mine[0].opens -ne $true -or $mine[0].fault.frames[-1].function -ne 'planted_shown') { $bad += "shown left $($mine.Count) faults" }
  if ($shown.Stacks -ne 1) { $bad += "shown left $($shown.Stacks) stacks in run.err" }

  $started = Invoke-Mode 'started'
  $mine = @($started.Faults | Where-Object { $_.fault.type -eq 'ZeroDivisionError' })
  "SUMMARY started: $($mine.Count) faults of the plant ($(@($mine | ForEach-Object { $_.where }) -join ', ')); planted stacks in run.err: $($started.Stacks)"

  $closed = Invoke-Mode 'closed'
  $cut = @($closed.Faults | Where-Object { $_.fault.type -match 'Connection|BrokenPipe' })
  "SUMMARY closed: $($closed.Faults.Count) faults, $($cut.Count) of a closed connection"
  foreach ($f in $closed.Faults) { "  $($f.where) $($f.fault.type) opens $($f.opens) more $($f.more) last line $($f.fault.frames[-1].file) $($f.fault.frames[-1].function)" }
  if (@($cut | Where-Object { $_.opens -ne $false }).Count) { $bad += 'a closed connection opens a report' }

  $told = @($none, $shown, $started, $closed | ForEach-Object { $_.Lines }) -join "`n"
  if ($told -match 'Secreto') { $bad += 'a fault carries the text of the error' }
} finally {
  Remove-TestHook
}
if ($bad) { $bad | ForEach-Object { "WRONG $_" }; throw 'item 3: WRONG' }
'ITEM 3: OK'
exit 0
