# The installed app with one .pyd of numpy renamed, its next start, and two starts at once. clean_machine.ps1 calls it at its end, with its last install still there.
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
  [DllImport("ntdll.dll")] public static extern int NtSuspendProcess(IntPtr process);
  [DllImport("ntdll.dll")] public static extern int NtResumeProcess(IntPtr process);
  public static void Close(IntPtr window) { PostMessage(window, 0x0010, IntPtr.Zero, IntPtr.Zero); }
}
'@

function Check([string]$What, [bool]$Ok) {
  if ($Ok) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:bad += $What }
}

# $Hold is how long the writer of the journal waits before its first line. $NoTurn takes out the timer of the dialog. $Plain plants nothing.
function Start-InDraft([string]$Draft, [string[]]$Argv = @(), [string]$Hold = '', [string]$NoTurn = '', [switch]$Plain) {
  $names = 'LOCALAPPDATA', 'XDG_CACHE_HOME', 'PROOF_LOG', 'PROOF_HOLD_S', 'PROOF_NO_TURN'
  $before = @{}
  $names | ForEach-Object { $before[$_] = [Environment]::GetEnvironmentVariable($_) }
  try {
    $env:LOCALAPPDATA = (New-Item -ItemType Directory -Force "$Draft\local").FullName
    $env:XDG_CACHE_HOME = (New-Item -ItemType Directory -Force "$Draft\cache").FullName
    $env:PROOF_LOG = if ($Plain) { '' } else { "$Draft\proof.log" }
    $env:PROOF_HOLD_S = $Hold
    $env:PROOF_NO_TURN = $NoTurn
    $p = if ($Argv) { Start-Process -FilePath $exe -ArgumentList $Argv -WorkingDirectory $app -PassThru }
         else { Start-Process -FilePath $exe -WorkingDirectory $app -PassThru }
    $null = $p.Handle
    $script:started += $p
    $p
  } finally { $names | ForEach-Object { [Environment]::SetEnvironmentVariable($_, $before[$_]) } }
}

function Get-Now { [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000 }

# What the plants wrote: the time, the pid and the text of each line, of one process when it is given.
function Read-Said([string]$Draft, $Process) {
  if (-not (Test-Path -LiteralPath "$Draft\proof.log")) { return }
  foreach ($line in @(Get-Content -LiteralPath "$Draft\proof.log" -Encoding UTF8)) {
    $at, $owner, $text = $line -split ' ', 3
    if ($text -and (-not $Process -or [int]$owner -eq $Process.Id)) {
      [pscustomobject]@{ At = [double]::Parse($at, [Globalization.CultureInfo]::InvariantCulture); Pid = [int]$owner; Text = $text }
    }
  }
}

function Show-Said([string]$Draft, [double]$Since) {
  Read-Said $Draft | ForEach-Object { Write-Host ("  {0,8:0.000} s  pid {1,-6} {2}" -f ($_.At - $Since), $_.Pid, $_.Text) }
}

function Wait-Said([string]$Draft, $Process, [string]$Text, [int]$Seconds) {
  $end = (Get-Date).AddSeconds($Seconds)
  while ((Get-Date) -lt $end) {
    $line = Read-Said $Draft $Process | Where-Object Text -eq $Text | Select-Object -First 1
    if ($line) { return $line }
    Start-Sleep -Milliseconds 20
  }
}

function Get-Kinds([string]$Draft) { @(Read-Raw $Draft | ForEach-Object { ($_ | ConvertFrom-Json).kind }) -join ' ' }

function Hide-File { Rename-Item -LiteralPath $native (Split-Path $away -Leaf) }
function Restore-File {
  Rename-Item -LiteralPath $away (Split-Path $native -Leaf)
  if ((Get-FileHash -LiteralPath $native).Hash -ne $hash) { throw 'the file that came back is another one' }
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

function Test-Window($Process) { [bool](Wait-Until 20 { @([Shown]::Of($Process.Id) | ForEach-Object { [Shown]::Title($_) }) -contains 'Ritmelli' }) }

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

function Stop-Started {
  $script:started | Where-Object { -not $_.HasExited } | ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue; $null = $_.WaitForExit(10000) }
  $null = Wait-Until 15 { -not (Get-Listeners '127.0.0.1') }
}

# The timer of the dialog. It is off when the lock went before the dialog. On, one beat finds the thread ended and stops it, and none comes after:
# each later one would write one more line. At most that one beat began after the lock went.
function Test-Beats([string]$Draft, $Process, [switch]$Held) {
  $timer = @(Read-Said $Draft $Process | Where-Object Text -like 'timer*' | ForEach-Object Text) -join ', '
  $last = @(Read-Said $Draft $Process | Where-Object Text -like 'last beat*')
  $since = if ($last) { [math]::Round((Get-Now) - $last[0].At, 1) }
  $stopped = $timer -eq 'timer on' -and $last.Count -eq 1 -and $last[0].Text -match '^last beat [1-9]\d*, [01] after the lock went$'
  $never = $timer -eq 'timer off' -and $last.Count -eq 0
  Check "$timer; $(@($last | ForEach-Object Text) -join ' / '); $since s since then" ($stopped -or ($never -and -not $Held))
}

# One app that breaks, with its writer held, and a healthy start half a second after it took the lock.
function Test-TwoStarts([string]$Name, [double]$Hold) {
  "`n======== two starts at once, $Name`: the writing held $([math]::Round($Hold, 1)) s"
  $draft = "$env:RUNNER_TEMP\draft-two-$Name"
  Hide-File
  $first = Start-InDraft $draft -Hold ([string]::Format([Globalization.CultureInfo]::InvariantCulture, '{0:0.0}', $Hold))
  $took = Wait-Said $draft $first 'claim free' 60
  Restore-File
  if (-not $took) { Check 'the first start took the lock' $false; Stop-Started; return }
  Start-Sleep -Milliseconds ([math]::Max(0, [int](500 - 1000 * ((Get-Now) - $took.At))))
  $second = Start-InDraft $draft
  "the second start is $([math]::Round((Get-Now) - $took.At, 2)) s after the lock was taken"
  $open = Wait-Open $second
  $dialog = [Shown]::Of($first.Id) | Where-Object { [Shown]::Title($_) } | Select-Object -First 1
  Show-Said $draft $took.At
  Check "the second start opens the window of the app: $open" ($open -and -not $second.HasExited)
  Check 'and that window is titled Ritmelli' (Test-Window $second)
  Check 'and no page in the browser' (-not (Read-Said $draft | Where-Object Text -like 'browser*'))
  Check 'with the error dialog of the first still open' ([bool]$dialog -and -not $first.HasExited)
  $done = Read-Said $draft $first | Where-Object Text -eq 'writer done' | Select-Object -First 1
  $freed = Read-Said $draft $first | Where-Object Text -eq 'release' | Select-Object -First 1
  $got = Read-Said $draft $second | Where-Object Text -eq 'claim free' | Select-Object -First 1
  Check 'the lock went after the writer was done, and before the second start got it' ($done -and $freed -and $got -and $done.At -le $freed.At -and $freed.At -le $got.At)
  "the second start asked for the lock: $(@(Read-Said $draft $second | Where-Object Text -like 'claim*' | ForEach-Object Text) -join ', ')"
  $told = @(Read-Raw $draft | ForEach-Object { $_ | ConvertFrom-Json })
  Show-Raw @(Read-Raw $draft)
  $kinds = @($told.kind)
  Check "the lines of the two do not mix: $($kinds -join ' ')" ((@($kinds | Select-Object -First 4) -join ' ') -eq 'start fault end start' -and $told[0].pid -eq $first.Id -and $told[3].pid -eq $second.Id -and @($told | Where-Object kind -eq 'start').Count -eq 2)
  Check "the start line of the second says previous '$($told[3].previous)'" ($told[3].previous -eq 'fault')
  Test-Beats $draft $first -Held
  if ($open) { $code = Close-App $second; Check "the second closes with exit code $code" ($code -eq 0) }
  if ($dialog) { $code = Close-Dialog $first $dialog; Check "the first ends with exit code $code once its dialog closes" ($code -eq 1) }
  Stop-Started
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
  $slowest = 0
  foreach ($case in @{ Name = 'shortcut'; Argv = @() }, @{ Name = 'link'; Argv = '--link', 'ritmelli://session/saturday-0123456789abcdef' }) {
    "`n======== the app opened by the $($case.Name), with the file renamed"
    $draft = "$env:RUNNER_TEMP\draft-$($case.Name)"
    Hide-File
    $first = Start-InDraft $draft $case.Argv
    $dialog = Get-Dialog $first
    Check "the error dialog is open, title '$(if ($dialog) { [Shown]::Title($dialog) })'" ([bool]$dialog -and -not $first.HasExited)
    $free = Wait-Said $draft $first 'release' 20
    Show-Said $draft $(if ($free) { $free.At } else { Get-Now })
    Check 'the lock went with the dialog still open' ($free -and -not $first.HasExited)
    $raw = @(Read-Raw $draft)
    Show-Raw $raw
    $told = @($raw | ForEach-Object { $_ | ConvertFrom-Json })
    Check "the lines: $(@($told.kind) -join ' ')" ((@($told.kind) -join ' ') -eq 'start fault end')
    $start, $fault, $end = $told
    Check "the type of the error: $($fault.fault.type), in $($fault.where)" ($fault.fault.type -in 'ImportError', 'ModuleNotFoundError' -and $fault.where -eq 'main')
    $line = @($fault.fault.frames | Where-Object { $_.file -eq 'transports/run.py' -and $_.ours })
    $source = Get-Content -LiteralPath "$PSScriptRoot\..\src\ritmelli\transports\run.py" -Encoding UTF8
    $asked = if ($line.Count -eq 1) { $source[$line[0].line - 1] }
    Check "the line of transports/run.py that asked for it: $(@($line.line) -join ' '), '$asked'" ($line.Count -eq 1 -and $asked -match '^from \S+ import ')
    $fault.fault.frames | ForEach-Object { Write-Host "    $($_.file):$($_.line) $($_.function) ours=$($_.ours)" }
    $ours = @($fault.fault.frames | Where-Object ours)
    Check "the last line of ours is in another file: $($ours[-1].file):$($ours[-1].line)" ($ours.Count -gt 1 -and $ours[-1].file -and $ours[-1].file -ne 'transports/run.py')
    Check "version $($start.version), channel $($start.channel), commit $($start.commit)" ($start.version -eq $info.version -and $start.channel -eq 'test' -and $start.commit -eq $info.commit)
    Check "end cause $($end.cause), lost $($end.lost)" ($end.cause -eq 'fault' -and $end.lost -eq 0)
    $whole = $raw -join "`n"
    Check 'no text of the error and no folder of the PC in the journal' ($whole -and $whole -notmatch 'PLEASE READ|No module named|Program Files|_multiarray_umath|draft-')
    $first.Refresh(); $cpu = $first.TotalProcessorTime
    Start-Sleep 10
    $first.Refresh()
    "the open dialog took $([math]::Round(($first.TotalProcessorTime - $cpu).TotalMilliseconds)) ms of the processor in 10 s"
    Test-Beats $draft $first

    "`n--- the file back, with that dialog still open"
    Restore-File
    $second = Start-InDraft $draft
    $began = Get-Now
    $open = Wait-Open $second
    $got = Read-Said $draft $second | Where-Object Text -like 'claim*' | Select-Object -First 1
    if ($got) { $slowest = [math]::Max($slowest, $got.At - $began); "it asked for the lock $([math]::Round($got.At - $began, 2)) s after its start: $($got.Text)" }
    Check "the app opens: window ready: $open" ($open -and -not $second.HasExited)
    Check 'and that window is titled Ritmelli' (Test-Window $second)
    Check 'the dialog of the first try is still open' (-not $first.HasExited -and @([Shown]::Of($first.Id)) -contains $dialog)
    $starts = @(Read-Raw $draft | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object kind -eq 'start')
    Check "its start line says previous '$($starts[-1].previous)'" ($starts.Count -eq 2 -and $starts[-1].pid -eq $second.Id -and $starts[-1].previous -eq 'fault')

    if ($case.Name -eq 'link') {
      "`n======== the open app answers, and one more start"
      $third = Start-InDraft $draft
      $null = $third.WaitForExit(40000)
      $asks = @(Read-Said $draft $third | ForEach-Object Text) -join ', '
      Check "it exits with $($third.ExitCode) and only asks once: $asks" ($third.HasExited -and $third.ExitCode -eq 0 -and $asks -eq 'claim taken')

      "`n======== the open app does not answer, and one more start"
      $paused = [Shown]::NtSuspendProcess($second.Handle)
      try {
        $before = @(Read-Raw $draft).Count
        $third = Start-InDraft $draft
        $null = $third.WaitForExit(60000)
        $after = @(Read-Raw $draft).Count
      } finally { $resumed = [Shown]::NtResumeProcess($second.Handle) }
      Check "the open app was stopped ($paused) and let go on ($resumed)" ($paused -eq 0 -and $resumed -eq 0)
      $asks = @(Read-Said $draft $third | ForEach-Object Text) -join ', '
      Check "it exits with $($third.ExitCode), after: $asks" ($third.HasExited -and $third.ExitCode -eq 0 -and $asks -match '^claim taken, claim taken, browser http://127\.0\.0\.1:8799/\S+$')
      Check "it wrote no line, with the open app still stopped: $before before, $after after" ($before -gt 0 -and $after -eq $before)
      Check 'it wrote no start line' (@(Read-Raw $draft | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object kind -eq 'start').Count -eq 2)
    }
    $code = Close-App $second
    Check "the app closes with exit code $code" ($code -eq 0)
    $code = Close-Dialog $first $dialog
    Check "the first try ends with exit code $code once its dialog closes" ($code -eq 1)
    "the kinds of all the lines: $(Get-Kinds $draft)"
    Stop-Started
  }

  "`n======== the shortcut once more, with nothing planted in the app"
  $draft = "$env:RUNNER_TEMP\draft-plain"
  Hide-File
  $first = Start-InDraft $draft -Plain
  $dialog = Get-Dialog $first
  Check 'the error dialog is open' ([bool]$dialog -and -not $first.HasExited)
  Check "the lines with it open: $(Get-Kinds $draft)" ((Get-Kinds $draft) -eq 'start fault end')
  Restore-File
  $second = Start-InDraft $draft -Plain
  $open = Wait-Open $second
  Check "with the file back, the app opens: window ready: $open" ($open -and -not $second.HasExited -and (Test-Window $second))
  Check 'the dialog of the first try is still open' (-not $first.HasExited -and @([Shown]::Of($first.Id)) -contains $dialog)
  $starts = @(Read-Raw $draft | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object kind -eq 'start')
  Check "its start line says previous '$($starts[-1].previous)'" ($starts.Count -eq 2 -and $starts[-1].pid -eq $second.Id -and $starts[-1].previous -eq 'fault')
  Check 'nothing planted wrote' (-not (Test-Path -LiteralPath "$draft\proof.log"))
  $code = Close-App $second
  Check "the app closes with exit code $code" ($code -eq 0)
  $code = Close-Dialog $first $dialog
  Check "the first try ends with exit code $code once its dialog closes" ($code -eq 1)
  Stop-Started

  Test-TwoStarts 'short' 2
  # Long enough for the second start to find the lock taken, and short enough for it to go in the 4 s that start waits.
  Test-TwoStarts 'long' ($slowest + 2.5)

  "`n======== what the timer is for: the same dialog with no timer, the writing held 2 s"
  $draft = "$env:RUNNER_TEMP\draft-no-timer"
  Hide-File
  $first = Start-InDraft $draft -Hold '2' -NoTurn '1'
  $dialog = Get-Dialog $first
  Start-Sleep 12
  $since = Read-Said $draft $first | Select-Object -First 1
  if ($since) { Show-Said $draft $since.At }
  "with the dialog open for 12 s, the lock went: $([bool](Read-Said $draft $first | Where-Object Text -eq 'release')); the lines: '$(Get-Kinds $draft)'"
  if ($dialog) { "exit code once its dialog closes: $(Close-Dialog $first $dialog); the lines then: '$(Get-Kinds $draft)'" }
  Restore-File
} finally {
  Stop-Started
  if (Test-Path -LiteralPath $away) { Rename-Item -LiteralPath $away (Split-Path $native -Leaf) }
  Remove-TestHook
}
if ($script:bad) { $script:bad | ForEach-Object { "WRONG $_" }; throw 'THE PROOF: WRONG' }
'THE PROOF: OK'
exit 0
