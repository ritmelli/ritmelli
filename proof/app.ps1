# Helpers of the throwaway proof: installs a build, opens it on a draft data folder, closes it and reads its journal.
#Requires -RunAsAdministrator
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$pc = 'http://127.0.0.1:8799'
$script:bad = @()
Add-Type -Namespace Proof -Name Win -MemberDefinition @'
[DllImport("kernel32.dll", SetLastError = true)] public static extern IntPtr OpenThread(uint access, bool inherit, uint thread);
[DllImport("kernel32.dll")] public static extern int SuspendThread(IntPtr thread);
[DllImport("kernel32.dll")] public static extern int ResumeThread(IntPtr thread);
[DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr handle);
[DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
[DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr window, int how);
[DllImport("user32.dll")] public static extern bool IsIconic(IntPtr window);
[DllImport("user32.dll")] public static extern bool IsHungAppWindow(IntPtr window);
'@

# A thread of this script, outside the app, that asks Windows about the window each 50 ms and writes down when the answer changes.
Add-Type -TypeDefinition @'
using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;
namespace Proof {
  public class Asker {
    [DllImport("user32.dll")] static extern bool IsHungAppWindow(IntPtr window);
    [DllImport("winmm.dll")] static extern uint timeBeginPeriod(uint period);
    [DllImport("winmm.dll")] static extern uint timeEndPeriod(uint period);
    public DateTime? FirstHung, LastBefore, FirstBack;
    public int Asked, Changes;
    public double Widest, Slowest;
    volatile bool stop;
    readonly Thread thread;
    public Asker(IntPtr window) {
      thread = new Thread(delegate() {
        timeBeginPeriod(1);
        bool hung = false;
        Stopwatch gap = Stopwatch.StartNew();
        while (!stop) {
          DateTime before = DateTime.UtcNow;
          if (Asked > 0) Widest = Math.Max(Widest, gap.Elapsed.TotalMilliseconds);
          gap.Restart();
          bool now = IsHungAppWindow(window);
          Slowest = Math.Max(Slowest, gap.Elapsed.TotalMilliseconds);
          Asked++;
          if (now != hung) Changes++;
          if (now && FirstHung == null) FirstHung = before;
          if (!now && FirstHung == null) LastBefore = before;
          if (!now && FirstHung != null && FirstBack == null) FirstBack = before;
          hung = now;
          Thread.Sleep(49);
        }
        timeEndPeriod(1);
      });
      thread.IsBackground = true;
      thread.Priority = ThreadPriority.AboveNormal;
      thread.Start();
    }
    public void Stop() { stop = true; thread.Join(); }
  }
  public static class Busy {
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window, uint message, IntPtr w, IntPtr l);
    [DllImport("kernel32.dll")] static extern int SuspendThread(IntPtr thread);
    // Windows never says that a window hangs while its thread waits for input. So the thread is suspended with messages of no effect (WM_NULL) still to read.
    public static int Hold(IntPtr window, IntPtr thread) {
      for (int each = 0; each < 4000; each++) PostMessage(window, 0, IntPtr.Zero, IntPtr.Zero);
      return SuspendThread(thread);
    }
  }
}
'@

function Say([string]$What) { Write-Host "$((Get-Date).ToUniversalTime().ToString('HH:mm:ss.fff')) $What" }

function Check([string]$What, [bool]$Ok) {
  if ($Ok) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:bad += $What }
}

function Finish([string]$Item) {
  if ($script:bad) { $script:bad | ForEach-Object { Write-Host "WRONG $_" }; throw "${Item}: WRONG" }
  Write-Host "${Item}: OK"
}

function Install-App([string]$Build) {
  $info, $setup = Get-Build $Build
  Set-TestHook
  Install $setup 0 "$env:RUNNER_TEMP\setup.log"
  $exe = Join-Path (Get-ItemProperty -LiteralPath $Is1).InstallLocation.TrimEnd('\') 'ritmelli.exe'
  Say "installed $exe, $((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion), commit $($info.commit), exe sha256 $((Get-FileHash -LiteralPath $exe).Hash)"
  $exe
}

function Open-App([string]$Exe, [string]$Draft, [hashtable]$With = @{}) {
  $before = @{ LOCALAPPDATA = $env:LOCALAPPDATA; XDG_CACHE_HOME = $env:XDG_CACHE_HOME }
  foreach ($n in $With.Keys) { $before[$n] = [Environment]::GetEnvironmentVariable($n) }
  try {
    $env:LOCALAPPDATA = (New-Item -ItemType Directory -Force "$Draft\local").FullName
    $env:XDG_CACHE_HOME = (New-Item -ItemType Directory -Force "$Draft\cache").FullName
    foreach ($n in $With.Keys) { [Environment]::SetEnvironmentVariable($n, $With[$n]) }
    $p = Start-Process -FilePath $Exe -WorkingDirectory (Split-Path $Exe) -PassThru
    $null = $p.Handle
  } finally { foreach ($n in $before.Keys) { [Environment]::SetEnvironmentVariable($n, $before[$n]) } }
  $listener = Wait-Until 90 { Get-Listeners '127.0.0.1' | Select-Object -First 1 }
  if (-not $listener -or $listener.OwningProcess -ne $p.Id) { throw "pid $($p.Id) does not listen on 8799; exited: $($p.HasExited)" }
  $ready = Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' }
  Say "the PC is on for $([Environment]::TickCount / 1000) s"
  Say "opened as pid $($p.Id), window ready: $([bool]$ready), with $(($With.Keys | ForEach-Object { "$_=$($With[$_])" }) -join ' ')"
  $p
}

function Test-Answers([int]$Seconds = 3) {
  (Invoke-Tool curl.exe @('-s', '-m', "$Seconds", '-o', 'NUL', '-w', '%{http_code}', "$pc/api/contract")).Out -eq '200'
}

function Close-App($App, [string]$How = 'shutdown') {
  $clock = [Diagnostics.Stopwatch]::StartNew()
  if ($How -eq 'window') {
    $App.Refresh()
    if (-not $App.CloseMainWindow()) { throw 'the window took no close message' }
  } else { $null = Send-Command $pc 'shutdown' -Timeout 10 }
  if (-not $App.WaitForExit(60000)) { Stop-Process -Id $App.Id -Force; throw "the app did not exit in 60 s after $How" }
  Say "closed by $How in $([math]::Round($clock.Elapsed.TotalSeconds, 2)) s, exit code $($App.ExitCode)"
  Check "exit code $($App.ExitCode)" ($App.ExitCode -eq 0)
  $left = Wait-Until 20 { -not (Get-Process ritmelli -ErrorAction SilentlyContinue) }
  Check 'no ritmelli.exe is left' ([bool]$left)
}

# The lines of the journal, printed whole but for the threads of a stall, of which only the stuck one is printed.
function Read-Journal([string]$Draft) {
  $file = "$Draft\local\Ritmelli\logs\diagnostics.jsonl"
  $told = @(Get-Content -LiteralPath $file -Encoding UTF8 | ForEach-Object { $_ | ConvertFrom-Json })
  Write-Host "--- diagnostics.jsonl, $($told.Count) lines"
  foreach ($each in $told) {
    if ($each.kind -eq 'stall') {
      Write-Host "  $($each | Select-Object * -ExcludeProperty threads | ConvertTo-Json -Compress -Depth 9), $(@($each.threads).Count) threads"
      foreach ($t in @($each.threads | Where-Object stuck)) {
        Write-Host "    stuck: $($t.name)"
        foreach ($f in $t.frames) { Write-Host "      $($f.file):$($f.line) $($f.function)" }
      }
    } else { $text = $each | ConvertTo-Json -Compress -Depth 9; Write-Host "  $($text.Substring(0, [math]::Min(600, $text.Length)))" }
  }
  $told
}

function Get-Moment($At) {
  if ($At -is [datetime]) { return $At.ToUniversalTime() }
  [DateTimeOffset]::Parse($At, [Globalization.CultureInfo]::InvariantCulture).UtcDateTime
}

# The two readings of the wait of a first line, in seconds since the PC started, which is the clock of the watch.
function Show-Wait($Stall) {
  $boot = [DateTime]::UtcNow.AddMilliseconds(-[Environment]::TickCount)
  $to = ((Get-Moment $Stall.at) - $boot).TotalSeconds
  $from = $to - $Stall.numbers.seconds
  $power = [math]::Pow(2, [math]::Floor([math]::Log($to, 2)))
  $crossed = if ($from -lt $power) { "it crossed $power s" } else { 'it crossed no power of two' }
  Say "the wait ran from $([math]::Round($from, 2)) s to $([math]::Round($to, 2)) s since the PC started: $crossed"
}

# The two lines of the window against the moment Windows first said, outside the app, that it does not respond.
function Test-Moments($Told, $Asker) {
  $stall, $over = @(Get-Stalls $Told | Where-Object code -eq 'stall.window')
  Say "Windows was asked $($Asker.Asked) times, at most $([math]::Round($Asker.Widest, 1)) ms apart, each answer in $([math]::Round($Asker.Slowest, 2)) ms at most; its answer changed $($Asker.Changes) times"
  $hung = $Asker.FirstHung
  if ($null -eq $hung -or $null -eq $Asker.FirstBack -or $null -eq $over) { Check 'Windows said that the window hangs, and the journal has both lines' $false; return }
  Say "Windows last said that the window responds at $($Asker.LastBefore.ToString('HH:mm:ss.fff')), first said that it does not at $($hung.ToString('HH:mm:ss.fff')), and that it does again at $($Asker.FirstBack.ToString('HH:mm:ss.fff'))"
  Check 'the answer changed twice, and no two asks were 200 ms apart' ($Asker.Changes -eq 2 -and $Asker.Widest -lt 200)
  Show-Wait $stall
  $after = ((Get-Moment $stall.at) - $hung).TotalSeconds
  Check "the first line came $([math]::Round($after, 3)) s after Windows first said it: 5 s to about 6 s" ($after -ge 4.94 -and $after -le 6.2)
  $began = ((Get-Moment $over.at).AddSeconds(-$over.numbers.lasted_seconds) - $hung).TotalSeconds
  Check "the second line at $($over.at), less its $([math]::Round($over.numbers.lasted_seconds, 3)) s, is $([math]::Round($began, 3)) s after that moment: 0 to about 1 s" ($began -ge -0.06 -and $began -le 1.2)
}

function Get-Stalls($Told) { @($Told | Where-Object { $_.kind -eq 'stall' -or $_.code -like 'stall.*' }) }

function Test-Quiet($Told) {
  Check "no stall in the journal: $((Get-Stalls $Told).Count)" ((Get-Stalls $Told).Count -eq 0)
  Check 'no fault of the watch' (@($Told | Where-Object where -eq 'stall-watch').Count -eq 0)
  Test-Whole $Told
}

function Test-Whole($Told) {
  $end = @($Told)[-1]
  Check "the journal has its first and its last line, and lost none: $(@($Told)[0].kind), $($end.kind) $($end.cause), lost $($end.lost)" (@($Told)[0].kind -eq 'start' -and $end.kind -eq 'end' -and $end.cause -eq 'closed' -and $end.lost -eq 0)
}

# The Python threads of the app as py-spy says them, each with its id of Windows, read from outside by a tool that does not stop it.
function Read-Threads($App) {
  $ErrorActionPreference = 'Continue'
  if (-not $script:spy) {
    $null = python -m pip install -q --disable-pip-version-check --target "$env:RUNNER_TEMP\py-spy" py-spy==0.4.1 2>&1
    $script:spy = (Get-ChildItem "$env:RUNNER_TEMP\py-spy" -Recurse -Filter py-spy.exe -ErrorAction SilentlyContinue | Select-Object -First 1).FullName
  }
  if (-not $script:spy) { throw 'py-spy did not come' }
  $out = @(& $script:spy dump --nonblocking --pid $App.Id 2>&1 | ForEach-Object { "$_" })
  @($out | ForEach-Object { if ($_ -match '^Thread (\d+) .*"(.*)"$') { [pscustomobject]@{ Id = [uint32]$Matches[1]; Name = $Matches[2] } } })
}

# The window of the app and the id of its thread.
function Get-Window($App) {
  $App.Refresh()
  $owner = [uint32]0
  $thread = [Proof.Win]::GetWindowThreadProcessId($App.MainWindowHandle, [ref]$owner)
  if (-not $thread -or $owner -ne $App.Id) { throw 'the app has no window' }
  [pscustomobject]@{ Handle = $App.MainWindowHandle; Thread = $thread }
}
