# Helpers of the throwaway proof: installs a build, opens it on a draft data folder, suspends it, closes it and reads its journal.
#Requires -RunAsAdministrator
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$pc = 'http://127.0.0.1:8799'
$script:bad = @()
Add-Type -Namespace Proof -Name Nt -MemberDefinition @'
[DllImport("ntdll.dll")] public static extern int NtSuspendProcess(IntPtr process);
[DllImport("ntdll.dll")] public static extern int NtResumeProcess(IntPtr process);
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

# Suspends the whole process for $Seconds, and shows that it was: no processor time, each thread suspended, no answer.
function Suspend-App($App, [int]$Seconds) {
  $App.Refresh(); $ran = $App.TotalProcessorTime.TotalMilliseconds
  Start-Sleep 10
  $App.Refresh(); $ran = $App.TotalProcessorTime.TotalMilliseconds - $ran
  if (-not (Test-Answers)) { throw 'the app does not answer before the suspension' }
  $code = [Proof.Nt]::NtSuspendProcess($App.Handle)
  $clock = [Diagnostics.Stopwatch]::StartNew()
  $App.Refresh(); $cpu = $App.TotalProcessorTime.TotalMilliseconds
  $answers = Test-Answers
  Start-Sleep -Milliseconds ([math]::Max(0, $Seconds * 1000 - $clock.ElapsedMilliseconds - 500))
  $App.Refresh()
  $moved = $App.TotalProcessorTime.TotalMilliseconds - $cpu
  $threads = @($App.Threads)
  $held = @($threads | Where-Object { $_.ThreadState -eq 'Wait' -and $_.WaitReason -eq 'Suspended' }).Count
  $states = @($threads | ForEach-Object { if ($_.ThreadState -eq 'Wait') { "Wait $($_.WaitReason)" } else { "$($_.ThreadState)" } } | Group-Object | ForEach-Object { "$($_.Count) $($_.Name)" }) -join ', '
  $running = @($threads | Where-Object { $_.ThreadState -in 'Running', 'Ready', 'Standby' }).Count
  Start-Sleep -Milliseconds ([math]::Max(0, $Seconds * 1000 - $clock.ElapsedMilliseconds))
  $back = [Proof.Nt]::NtResumeProcess($App.Handle)
  $took = $clock.Elapsed.TotalSeconds
  Say "suspended for $([math]::Round($took, 2)) s (codes $code and $back): processor time in it $moved ms, $held of $($threads.Count) threads suspended, answered in it: $answers; in the 10 s before it, $ran ms of processor time"
  Say "threads in it: $states"
  Check "the suspension of $Seconds s was real" ($code -eq 0 -and $back -eq 0 -and $moved -eq 0 -and $ran -gt 0 -and $held -gt 0 -and $running -eq 0 -and -not $answers)
  Check 'the app answers again' ([bool](Wait-Until 20 { Test-Answers }))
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

# The three lines that say the whole app stood still, in the order of the journal.
function Get-Whole($Told) { @($Told | Where-Object { $_.code -in 'stall.interpreter', 'app.slept', 'app.suspended' }) }

function Format-Whole($Told) {
  $said = @(Get-Whole $Told | ForEach-Object { "$($_.code) $([math]::Round($(if ($_.kind -eq 'stall') { $_.numbers.seconds } else { $_.numbers.lasted_seconds }), 3)) s" }) -join ', '
  if ($said) { $said } else { 'none' }
}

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
