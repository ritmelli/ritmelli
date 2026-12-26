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
