# The installed app crashes before its first read of the event log, and the next opening writes that crash once.
# Only on a PC to throw away, as an administrator: it moves the clock, and puts it back.
param([Parameter(Mandatory)][string]$Exe)
$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:GITHUB_JOB -ne 'e2e-clean' -or $env:GITHUB_EVENT_NAME -ne 'pull_request') {
  throw 'This trial requires a disposable GitHub-hosted Clean machine job'
}
$request = (Get-Content -Raw -LiteralPath $env:GITHUB_EVENT_PATH | ConvertFrom-Json).pull_request
if (-not $request.draft -or $request.base.sha -ne '53f5e3513008af837686149f38c6044f505730e3' -or
    $request.head.ref -ne 'native-crash-since-last-run-a2661b-proof' -or $request.head.repo.full_name -ne 'ritmelli/ritmelli') {
  throw 'Unexpected trial draft or base'
}
"Trial base $($request.base.sha), head $($request.head.sha)"
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$app, $pc, $bad = (Split-Path $Exe), 'http://127.0.0.1:8799', @()
Add-Type -Namespace Proof -Name Native -MemberDefinition @'
[DllImport("kernel32", SetLastError = true)] public static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
[DllImport("kernel32", SetLastError = true)] public static extern IntPtr CreateRemoteThread(IntPtr process, IntPtr security, IntPtr stack, IntPtr start, IntPtr argument, uint flags, IntPtr id);
[DllImport("kernel32", CharSet = CharSet.Unicode)] public static extern IntPtr LoadLibraryW(string file);
[DllImport("kernel32", CharSet = CharSet.Ansi)] public static extern IntPtr GetProcAddress(IntPtr module, string name);
'@
function Check([string]$What, [bool]$Ok) { if ($Ok) { "ok    $What" } else { "WRONG $What"; $script:bad += $What } }
function Format-Time($At) { ([datetimeoffset]$At).UtcDateTime.ToString('HH:mm:ss.fff') }
function Move-Clock([int]$Minutes) {
  $null = Set-Date (Get-Date).AddMinutes($Minutes)
  $offset = ([datetime]::UtcNow - $savedUtc.Add($watch.Elapsed)).TotalSeconds
  Check "clock offset $offset seconds" ([math]::Abs($offset - 60 * $Minutes) -lt 2)
}
function Restore-Time {
  $count = $bad.Count
  try {
    if ($case -ne 'the clock is right' -or [math]::Abs(([datetime]::UtcNow - $savedUtc.Add($watch.Elapsed)).TotalSeconds) -ge 1) {
      $null = Set-Date -Date ($savedUtc.Add($watch.Elapsed).ToLocalTime())
    }
  } catch { Check 'reset clock' $false }
  foreach ($name in $saved.Keys) {
    try {
      if ([string](Get-Service $name).Status -ne $saved[$name]) {
        if ($saved[$name] -eq 'Running') { Start-Service $name } else { Stop-Service $name }
      }
    } catch { Check "restore $name" $false }
  }
  foreach ($name in $saved.Keys) {
    try {
      $now = [string](Get-Service $name).Status
      Check "$name restored to $($saved[$name]), actual $now" ($now -eq $saved[$name])
    } catch { Check "verify $name" $false }
  }
  $drift = [math]::Abs(([datetime]::UtcNow - $savedUtc.Add($watch.Elapsed)).TotalSeconds)
  Check "UTC restored allowing for $($watch.Elapsed), error $drift seconds" ($drift -lt 2)
  if ($bad.Count -ne $count) { throw 'Clock or service cleanup failed' }
}
function Open-App {
  $before = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = 'local', 'cache' | ForEach-Object { (New-Item -ItemType Directory -Force "$data\$_").FullName }
  $script:opened = Start-Process $Exe -WorkingDirectory $app -PassThru
  $null = $opened.Handle
  $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $before
  if (-not (Wait-Until 90 { $opened.HasExited -or (Get-Listeners '127.0.0.1') }) -or $opened.HasExited) { throw 'the app did not listen' }
}
function Send-Focus {
  $sent = Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' }
  if (-not $sent) { throw 'the app took no command in 60 s' }
}
# Each opening writes the bookmarks again at its first read, then the app closes by its own command.
function Read-Opening {
  $old = if (Test-Path $marks) { (Get-Item $marks).LastWriteTimeUtc }
  Open-App
  if (-not (Wait-Until 90 { (Test-Path $marks) -and (Get-Item $marks).LastWriteTimeUtc -ne $old -and (Select-String -LiteralPath $marks -Pattern '"crashes"' -Quiet) })) { throw 'no line crashes in 90 s' }
  Start-Sleep 3
  Send-Focus
  $null = Send-Command $pc 'shutdown' -Timeout 10
  if (-not $opened.WaitForExit(30000)) { throw 'the app did not close in 30 s' }
  $script:told = @(Get-Content $journal -Encoding UTF8 | Where-Object { $_ -match '"kind": "crash"' })
}
function Get-Logged([int]$Id) {
  Get-WinEvent -FilterHashtable @{ LogName = 'Application'; ProviderName = 'Application Error'; Id = 1000 } -ErrorAction SilentlyContinue |
    Where-Object { [Convert]::ToInt32(([xml]$_.ToXml()).Event.EventData.SelectNodes('*').Item(8).InnerText, 16) -eq $Id }
}
function Invoke-Crash {
  $dll = Wait-Until 10 { $opened.Refresh(); $opened.Modules | Where-Object ModuleName -eq 'voz.dll' }
  $mine = [Proof.Native]::LoadLibraryW($dll.FileName)
  $start = [IntPtr]([Proof.Native]::GetProcAddress($mine, 'voz_usado').ToInt64() - $mine.ToInt64() + $dll.BaseAddress.ToInt64())
  $process, $none = [Proof.Native]::OpenProcess(0x1FFFFF, $false, $opened.Id), [IntPtr]::Zero
  if ([Proof.Native]::CreateRemoteThread($process, $none, $none, $start, [IntPtr]1, 0, $none) -eq $none) { throw "no thread: $([Runtime.InteropServices.Marshal]::GetLastWin32Error())" }
  if (-not $opened.WaitForExit(90000)) { throw 'the app still runs 90 s after the crash' }
}
# What the crash left running, only from the folder of the app or on its data.
function Clear-Left {
  @(Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like "$app\*" }) + @(Get-WebView2 "$data\local\Ritmelli") | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
"Windows $((Get-CimInstance Win32_OperatingSystem).Version), the app $((Get-Item $Exe).VersionInfo.ProductVersion)"
Set-TestHook
try {
  foreach ($case in 'the clock is right', 'the clock goes back while the app is open', 'the clock goes back after the app died') {
    "`n== $case"
    $savedUtc = [datetime]::UtcNow
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $saved = [ordered]@{}
    foreach ($name in 'vmictimesync', 'w32time') {
      $saved[$name] = [string](Get-Service $name).Status
      if ($saved[$name] -notin 'Running', 'Stopped') { throw "Unstable initial state of $name" }
    }
    "Before: $($savedUtc.ToString('o')), vmictimesync $($saved.vmictimesync), w32time $($saved.w32time)"
    $data = "$env:RUNNER_TEMP\crash-$([guid]::NewGuid())"
    $journal, $marks = "$data\local\Ritmelli\logs\diagnostics.jsonl", "$data\local\Ritmelli\logs\aftermath.json"
    try {
      if ($case -ne 'the clock is right') {
        foreach ($name in $saved.Keys) {
          if ((Get-Service $name).Status -ne 'Stopped') { Stop-Service $name }
        }
        "  $((Get-Service vmictimesync, w32time | ForEach-Object { "$($_.Name) $($_.Status)" }) -join ', ')"
      }
      Open-App
      $id = $opened.Id
      if ($case -match 'while') { Move-Clock -10; Send-Focus }
      Invoke-Crash
      Check ('the app died with 0x{0:X8}' -f $opened.ExitCode) ($opened.ExitCode -eq -1073741819)
      $logged = @(Wait-Until 60 { Get-Logged $id })
      Start-Sleep 3
      $logged = @(Get-Logged $id)
      Check "events 1000 of the pid ${id}: $($logged.Count)" ($logged.Count -eq 1)
      if ($case -match 'after') { Move-Clock -10 }
      Check 'aftermath.json does not exist' (-not (Test-Path $marks))
      $began = [datetimeoffset](Get-Content $journal -Encoding UTF8 -TotalCount 1 | ConvertFrom-Json).at
      $at = [datetimeoffset]$logged[0].TimeCreated
      "  start line $(Format-Time $began), event $(Format-Time $at), journal written $(Format-Time (Get-Item $journal).LastWriteTime), now $(Format-Time (Get-Date))"
      if ($case -match 'while') { Check 'the event is from before the start line' ($at -lt $began) }
      if ($case -match 'after') { Check 'the event is still to come' ($at -gt (Get-Date)) }
      Clear-Left
      Read-Opening
      $first = (Get-Content $journal, $marks -Encoding UTF8) -join "`n"
      $one = $told | Select-Object -First 1 | ConvertFrom-Json
      Check "crashes on first reopening: $($told.Count), matching pid $id" ($told.Count -eq 1 -and $one.numbers.pid -eq $id)
      Check 'process app, module other, opens true, exception 3221225477' ($one.process -eq 'app' -and $one.module -eq 'other' -and $one.opens -eq $true -and $one.numbers.exception -eq 3221225477)
      Read-Opening
      Check "crashes after one more opening: $($told.Count)" ($told.Count -eq 1)
      $all = $first + "`n" + ((Get-Content $journal, $marks -Encoding UTF8) -join "`n")
      $found = @($env:USERNAME, $env:COMPUTERNAME, 'Program Files', 'S-1-5-', 'voz.dll' | Where-Object { $all.IndexOf($_, [StringComparison]::OrdinalIgnoreCase) -ge 0 })
      Check "no name of the user or the PC, folder, account or voz.dll in the $($all.Length) characters of both files" (-not $found)
      Check 'no fault of aftermath' (-not ($all -split "`n" | Where-Object { $_ -match '"kind": "fault"' -and $_ -match 'aftermath' }))
    } finally {
      Restore-Time
    }
  }
} finally {
  if ($opened -and -not $opened.HasExited) { Stop-Process -Id $opened.Id -Force }
  try { Clear-Left } finally { Remove-TestHook }
}
if ($bad) { throw "THE CRASH: WRONG, $($bad -join '; ')" }
'THE CRASH: OK'
