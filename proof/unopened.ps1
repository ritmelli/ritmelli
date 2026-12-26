# Item 2: the installed app with one .pyd of numpy renamed. clean_machine.ps1 calls it at its end, with its last install still there.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$info, $package = Read-Build $Build
$pc = 'http://127.0.0.1:8799'
$script:bad = @()
$script:started = @()
"build-info.json: version $($info.version), commit $($info.commit), channel $($info.channel); GITHUB_SHA $($env:GITHUB_SHA)"

Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
public static class Shown {
  delegate bool Each(IntPtr window, IntPtr given);
  [DllImport("user32.dll")] static extern bool EnumWindows(Each each, IntPtr given);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent, Each each, IntPtr given);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr window, StringBuilder text, int most);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr window, uint message, IntPtr most, StringBuilder text);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window, uint message, IntPtr a, IntPtr b);
  static string Text(IntPtr window) { var text = new StringBuilder(20000); SendMessage(window, 0x000D, (IntPtr)20000, text); return text.ToString(); }
  public static IntPtr[] Of(uint process) {
    var found = new List<IntPtr>();
    EnumWindows((window, _) => { uint owner; GetWindowThreadProcessId(window, out owner); if (owner == process && IsWindowVisible(window)) found.Add(window); return true; }, IntPtr.Zero);
    return found.ToArray();
  }
  public static string Title(IntPtr window) { var text = new StringBuilder(500); GetWindowText(window, text, 500); return text.ToString(); }
  public static string Inside(IntPtr window) {
    var all = new StringBuilder();
    EnumChildWindows(window, (child, _) => { all.Append(Text(child)).Append("\n"); return true; }, IntPtr.Zero);
    return all.ToString();
  }
  public static void Close(IntPtr window) { PostMessage(window, 0x0010, IntPtr.Zero, IntPtr.Zero); }
}
'@

function Check([string]$What, [bool]$Ok) {
  if ($Ok) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:bad += $What }
}

function Start-InDraft([string]$Draft) {
  $before = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  try {
    $env:LOCALAPPDATA = (New-Item -ItemType Directory -Force "$Draft\local").FullName
    $env:XDG_CACHE_HOME = (New-Item -ItemType Directory -Force "$Draft\cache").FullName
    $p = Start-Process -FilePath $exe -WorkingDirectory $app -PassThru
    $null = $p.Handle
    $script:started += $p
    $p
  } finally { $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $before }
}

function Read-Raw([string]$Draft) {
  $file = "$Draft\local\Ritmelli\logs\diagnostics.jsonl"
  if (Test-Path -LiteralPath $file) { Get-Content -LiteralPath $file -Encoding UTF8 }
}

function Show-Raw([string[]]$Raw) {
  $Raw | ForEach-Object { Write-Host "  $($_.Substring(0, [math]::Min(2500, $_.Length)))" }
}

function Get-Dialog($Process) {
  $end = (Get-Date).AddSeconds(60)
  while ((Get-Date) -lt $end -and -not $Process.HasExited) {
    $window = [Shown]::Of($Process.Id) | Where-Object { [Shown]::Title($_) } | Select-Object -First 1
    if ($window) { Start-Sleep 1; return $window }
    Start-Sleep -Milliseconds 200
  }
}

function Close-Dialog($Process, [IntPtr]$Window) {
  [Shown]::Close($Window)
  if (-not $Process.WaitForExit(20000)) { return 'still there after 20 s' }
  $Process.ExitCode
}

# Gives whether the window of the app is there, so that the shutdown closes it.
function Wait-Open($Process) {
  $listener = Wait-Until 90 { if ($Process.HasExited) { return 'gone' }; Get-Listeners '127.0.0.1' | Select-Object -First 1 }
  if (-not $listener -or $listener -eq 'gone') { return $false }
  [bool](Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' })
}

function Close-App($Process) {
  $null = Send-Command $pc 'shutdown' -Timeout 10
  if (-not $Process.WaitForExit(30000)) { return 'still there after 30 s' }
  $null = Wait-Until 15 { -not (Get-Listeners '127.0.0.1') }
  $Process.ExitCode
}

Set-TestHook
$app = (Get-ItemProperty -LiteralPath $Is1).InstallLocation.TrimEnd('\')
$exe = Join-Path $app 'ritmelli.exe'
$native = @(Get-ChildItem -LiteralPath "$app\_internal\numpy" -Recurse -File -Filter '_multiarray_umath*.pyd')
if ($native.Count -ne 1) { throw "numpy has $($native.Count) files _multiarray_umath*.pyd" }
$native = $native[0].FullName
$away = "$native.away"
$hash = (Get-FileHash -LiteralPath $native).Hash
"installed $((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion) in $app; the file is $($native.Substring($app.Length + 1))"
try {
  "`n======== the first try, with the file renamed"
  $draft = "$env:RUNNER_TEMP\draft-unopened"
  Rename-Item -LiteralPath $native (Split-Path $away -Leaf)
  Check 'the file is away' (-not (Test-Path -LiteralPath $native))
  $first = Start-InDraft $draft
  $dialog = Get-Dialog $first
  Check "the error dialog is open, pid $($first.Id), title '$(if ($dialog) { [Shown]::Title($dialog) })'" ([bool]$dialog -and -not $first.HasExited)
  if ($dialog) { "--- the text of the dialog"; $text = [Shown]::Inside($dialog); $text.Substring(0, [math]::Min(3000, $text.Length)) }
  "--- the files in the data folder: $(@(Get-ChildItem "$draft\local" -Recurse -File | ForEach-Object Name) -join ' ')"
  $raw = @(Read-Raw $draft)
  "--- diagnostics.jsonl, with the dialog still open"
  Show-Raw $raw
  $told = @($raw | ForEach-Object { $_ | ConvertFrom-Json })
  Check "the lines: $(@($told.kind) -join ' ')" ((@($told.kind) -join ' ') -eq 'start fault end')
  $start, $fault, $end = $told
  $type = $fault.fault.type
  Check "the type of the error: $type, in $($fault.where)" ($type -in 'ImportError', 'ModuleNotFoundError' -and $fault.where -eq 'main')
  $line = @($fault.fault.frames | Where-Object { $_.file -eq 'transports/run.py' -and $_.ours })
  $source = Get-Content -LiteralPath "$PSScriptRoot\..\src\ritmelli\transports\run.py" -Encoding UTF8
  $asked = if ($line.Count -eq 1) { $source[$line[0].line - 1] }
  Check "the line of transports/run.py that asked for it: $(@($line.line) -join ' '), '$asked'" ($line.Count -eq 1 -and $asked -match '^from \S+ import ')
  Check "version $($start.version)" ($start.version -and $start.version -eq $info.version)
  Check "commit $($start.commit)" ($start.commit -and $start.commit -eq $info.commit -and $start.commit -eq $env:GITHUB_SHA)
  Check "channel $($start.channel)" ($start.channel -eq 'test')
  Check "pid $($start.pid), previous '$($start.previous)'" ($start.pid -eq $first.Id -and $null -eq $start.previous)
  Check "end cause $($end.cause), lost $($end.lost)" ($end.cause -eq 'fault' -and $end.lost -eq 0)
  $whole = $raw -join "`n"
  Check 'no text of the error and no folder of the PC in the journal' ($whole -and $whole -notmatch 'PLEASE READ|No module named|Program Files|_multiarray_umath|draft-unopened')

  "`n======== the file back, with the dialog of the first try still open"
  Rename-Item -LiteralPath $away (Split-Path $native -Leaf)
  Check 'the file is back, the same one' ((Get-FileHash -LiteralPath $native).Hash -eq $hash)
  $second = Start-InDraft $draft
  $open = Wait-Open $second
  Check "the app opens: pid $($second.Id), window ready: $open" ($open -and -not $second.HasExited)
  $still = -not $first.HasExited -and @([Shown]::Of($first.Id)) -contains $dialog
  Check 'the dialog of the first try is still open' $still
  $raw = @(Read-Raw $draft)
  "--- diagnostics.jsonl, from its fourth line"
  Show-Raw @($raw | Select-Object -Skip 3)
  $starts = @($raw | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object kind -eq 'start')
  Check "two start lines, the last of pid $($starts[-1].pid) with previous '$($starts[-1].previous)'" ($starts.Count -eq 2 -and $starts[-1].pid -eq $second.Id -and $starts[-1].previous -eq 'fault')

  "`n======== beyond the card: the file renamed again, and a start while that app is open"
  try {
    $before = @(Read-Raw $draft).Count
    Start-Sleep 20
    "BEYOND: lines the open app added in 20 s alone, with every file in place: $(@(Read-Raw $draft).Count - $before)"
    Show-Raw @(Read-Raw $draft | Select-Object -Skip $before)
    $before = @(Read-Raw $draft).Count
    Rename-Item -LiteralPath $native (Split-Path $away -Leaf)
    Start-Sleep 20
    "BEYOND: lines it added in 20 s alone, with the file renamed: $(@(Read-Raw $draft).Count - $before)"
    Show-Raw @(Read-Raw $draft | Select-Object -Skip $before)
    $before = @(Read-Raw $draft).Count
    $third = Start-InDraft $draft
    $other = Get-Dialog $third
    Start-Sleep 5
    "BEYOND: the third start is pid $($third.Id), $([math]::Round(((Get-Date) - $third.StartTime).TotalSeconds, 1)) s old, and the open app is $([math]::Round(((Get-Date) - $second.StartTime).TotalSeconds, 1)) s old"
    "BEYOND: the third start shows '$(if ($other) { [Shown]::Title($other) })'; lines added since it began: $(@(Read-Raw $draft).Count - $before)"
    Show-Raw @(Read-Raw $draft | Select-Object -Skip $before)
    if ($other) { "BEYOND: exit code of the third start once its dialog closes: $(Close-Dialog $third $other)" }
  } catch { "BEYOND: not measured: $_" }
  if (Test-Path -LiteralPath $away) { Rename-Item -LiteralPath $away (Split-Path $native -Leaf) }

  "`n======== the end"
  $code = Close-App $second
  Check "the app closes with exit code $code" ($code -eq 0)
  "BEYOND: exit code of the first try once its dialog closes: $(Close-Dialog $first $dialog)"
  "--- the whole journal"
  Show-Raw @(Read-Raw $draft)
  "--- the kinds of all the lines: $(@(Read-Raw $draft | ForEach-Object { ($_ | ConvertFrom-Json).kind }) -join ' ')"
} finally {
  $script:started | Where-Object { -not $_.HasExited } | ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }
  if (Test-Path -LiteralPath $away) { Rename-Item -LiteralPath $away (Split-Path $native -Leaf) }
  Remove-TestHook
}
if ($script:bad) { $script:bad | ForEach-Object { "WRONG $_" }; throw 'ITEM 2: WRONG' }
'ITEM 2: OK'
exit 0
