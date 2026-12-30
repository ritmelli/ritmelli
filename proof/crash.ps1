# A source that the installed app opened crashes, and later the app itself, each by a thread that starts at address 1.
# The next opening writes each crash once. Only on a runner to throw away, as an administrator.
param([Parameter(Mandatory)][string]$Exe, [switch]$Base)
$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted') { throw 'only on a disposable runner of GitHub' }
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
# The build of the base tells the crash of the child as one of the app, with the mark.
$name, $marked = if ($Base) { 'app', $true } else { 'source', $false }
$app, $pc, $bad, $data = (Split-Path $Exe), 'http://127.0.0.1:8799', @(), "$env:RUNNER_TEMP\crash-$([guid]::NewGuid())"
$journal, $marks = "$data\local\Ritmelli\logs\diagnostics.jsonl", "$data\local\Ritmelli\logs\aftermath.json"
$AccessViolation, $began = 3221225477, (Get-Date)
Add-Type -Namespace Proof -Name Native -MemberDefinition @'
[DllImport("kernel32", SetLastError = true)] public static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
[DllImport("kernel32", SetLastError = true)] public static extern IntPtr CreateRemoteThread(IntPtr process, IntPtr security, IntPtr stack, IntPtr start, IntPtr argument, uint flags, IntPtr id);
[DllImport("kernel32", SetLastError = true)] public static extern uint WaitForSingleObject(IntPtr process, uint ms);
[DllImport("kernel32", SetLastError = true)] public static extern bool GetExitCodeProcess(IntPtr process, out uint code);
[DllImport("kernel32", SetLastError = true)] public static extern bool CloseHandle(IntPtr handle);
'@
function Check([string]$What, [bool]$Ok) { if ($Ok) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:bad += $What } }
function Read-Lines { @(Get-Content $journal -Encoding UTF8) }
function Read-Crashes {
  $lines = @(Read-Lines | Where-Object { $_ -match '"kind": "crash"' })
  $lines | ForEach-Object { Write-Host "  $_" }
  $lines | ForEach-Object { $_ | ConvertFrom-Json }
}
function Test-Answers { [bool](Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' }) }
# Each opening writes the bookmarks again at its first read.
function Open-App {
  $old = if (Test-Path $marks) { (Get-Item $marks).LastWriteTimeUtc }
  $before = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = 'local', 'cache' | ForEach-Object { (New-Item -ItemType Directory -Force "$data\$_").FullName }
  $script:opened = Start-Process $Exe -WorkingDirectory $app -PassThru
  $null = $opened.Handle
  $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $before
  if (-not (Wait-Until 90 { $opened.HasExited -or (Get-Listeners '127.0.0.1') }) -or $opened.HasExited) { throw 'the app did not listen' }
  if (-not (Wait-Until 90 { (Test-Path $marks) -and (Get-Item $marks).LastWriteTimeUtc -ne $old -and (Select-String -LiteralPath $marks -Pattern '"crashes"' -Quiet) })) { throw 'no line crashes in 90 s' }
  Start-Sleep 5
}
function Close-App {
  if (-not (Test-Answers)) { throw 'the app took no command in 60 s' }
  $null = Send-Command $pc 'shutdown' -Timeout 10
  if (-not $opened.WaitForExit(30000)) { throw 'the app did not close in 30 s' }
}
function Invoke-Crash([int]$Id) {
  $none = [IntPtr]::Zero
  $process = [Proof.Native]::OpenProcess(0x1FFFFF, $false, $Id)
  if ($process -eq $none) { throw "no handle: $([Runtime.InteropServices.Marshal]::GetLastWin32Error())" }
  $thread = [Proof.Native]::CreateRemoteThread($process, $none, $none, [IntPtr]1, $none, 0, $none)
  if ($thread -eq $none) { throw "no thread: $([Runtime.InteropServices.Marshal]::GetLastWin32Error())" }
  if ([Proof.Native]::WaitForSingleObject($process, 90000) -ne 0) { throw "$Id still runs 90 s after the crash" }
  [uint32]$code = 0
  $null = [Proof.Native]::GetExitCodeProcess($process, [ref]$code)
  $null = [Proof.Native]::CloseHandle($thread), [Proof.Native]::CloseHandle($process)
  Check ("$Id died with 0x{0:X8}" -f $code) ($code -eq $AccessViolation)
}
function Test-Logged([int]$Id) {
  $find = {
    Get-WinEvent -FilterHashtable @{ LogName = 'Application'; ProviderName = 'Application Error'; Id = 1000; StartTime = $began } -ErrorAction SilentlyContinue |
      Where-Object { [Convert]::ToInt32(([xml]$_.ToXml()).Event.EventData.SelectNodes('*').Item(8).InnerText, 16) -eq $Id }
  }
  $null = Wait-Until 60 $find
  Start-Sleep 3
  $logged = @(& $find)
  Check "events 1000 of the pid ${Id}: $($logged.Count)" ($logged.Count -eq 1)
}
function Test-Crash($One, [string]$Process, [int]$Id, [bool]$Opens) {
  Check "a crash of $Process, pid $Id, exception 3221225477, module other, opens $Opens" ($One.process -eq $Process -and $One.numbers.pid -eq $Id -and $One.numbers.exception -eq $AccessViolation -and $One.module -eq 'other' -and $One.opens -eq $Opens)
}
# What the crash of the app left running, only from its folder or on its data.
function Clear-Left {
  @(Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like "$app\*" }) + @(Get-WebView2 "$data\local\Ritmelli") | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
function Find-Source { @(Get-CimInstance Win32_Process -Filter "ParentProcessId = $($opened.Id)" | Where-Object { $_.ExecutablePath -eq $Exe -and $_.CommandLine -match ' --source ' }) }

"Windows $((Get-CimInstance Win32_OperatingSystem).Version), the build of the $(if ($Base) { 'base' } else { 'head' }), $((Get-Item $Exe).VersionInfo.ProductVersion), sha256 $((Get-FileHash $Exe).Hash)"
"build-info.json: commit $((Get-Content "$env:RUNNER_TEMP\build\build-info.json" -Raw | ConvertFrom-Json).commit)"
Set-TestHook
try {
  "`n== 1. fresh data, and a source crashes"
  Open-App
  Check 'no crash in the journal yet' (@(Read-Crashes).Count -eq 0)
  if (-not (Find-Source)) {
    '  no source runs: a search opens one'
    $null = Invoke-Tool curl.exe @('-s', '-m', '60', '-o', 'NUL', '-H', 'Content-Type: application/json', '-d', '{\"text\": \"piano\"}', "$pc/api/command/search")
    if (-not (Wait-Until 60 { Find-Source })) { throw 'no source runs' }
  }
  $source = [int]@(Find-Source)[0].ProcessId
  "  the app is $($opened.Id), the source is $source, of $(@(Find-Source).Count)"
  $lines = @(Read-Lines).Count
  Invoke-Crash $source
  Check 'the app is open and answers a command' ((Test-Answers) -and -not $opened.HasExited)
  Test-Logged $source
  $after = @(Read-Lines | Select-Object -Skip $lines | ForEach-Object { $_ | ConvertFrom-Json })
  $child = @($after | Where-Object kind -eq 'child')
  $child | ForEach-Object { Write-Host "  $($_ | ConvertTo-Json -Compress -Depth 5)" }
  Check "one child line, of source, pid $source, exit 3221225477" ($child.Count -eq 1 -and $child[0].process -eq 'source' -and $child[0].numbers.pid -eq $source -and $child[0].numbers.exit -eq $AccessViolation)
  $opens = @($after | Where-Object opens -eq $true)
  $opens | ForEach-Object { Write-Host "  opens a report: kind $($_.kind), process $($_.process), where $($_.where)" }
  $at = [array]::IndexOf($after, $child[0])
  $one = $opens.Count -eq 1 -and ([object]::ReferenceEquals($opens[0], $child[0]) -or ($opens[0].kind -eq 'fault' -and $opens[0].process -eq 'source' -and [object]::ReferenceEquals($opens[0], $after[$at + 1])))
  Check "lines with opens true after the crash: $($opens.Count), the child or the fault right after it" $one
  Close-App

  "`n== 2. two more openings"
  foreach ($n in 1, 2) {
    Open-App
    $told = @(Read-Crashes)
    Check "crash lines after opening ${n}: $($told.Count)" ($told.Count -eq 1)
    Test-Crash $told[0] $name $source $marked
    if ($n -eq 1) { Close-App }
  }

  "`n== 3. the app crashes, then two more openings"
  $id = $opened.Id
  Invoke-Crash $id
  Test-Logged $id
  Clear-Left
  foreach ($n in 1, 2) {
    Open-App
    $told = @(Read-Crashes)
    Check "crash lines after opening ${n}: $($told.Count)" ($told.Count -eq 2)
    Test-Crash $told[0] $name $source $marked
    Test-Crash $told[1] 'app' $id $true
    Close-App
  }

  "`n== 4. what the two files hold"
  "  aftermath.json: $((Get-Content $marks) -join ' ')"
  $all = (Get-Content $journal, $marks -Encoding UTF8) -join "`n"
  $found = @($env:USERNAME, $env:COMPUTERNAME, 'Program Files', 'S-1-5-' | Where-Object { $all.IndexOf($_, [StringComparison]::OrdinalIgnoreCase) -ge 0 })
  Check "no name of the user or of the PC, Program Files or S-1-5- in the $($all.Length) characters of both files" ($found.Count -eq 0)
  Check 'no fault of aftermath' (-not ($all -split "`n" | Where-Object { $_ -match '"kind": "fault"' -and $_ -match 'aftermath' }))
} finally {
  if ($opened -and -not $opened.HasExited) { Stop-Process -Id $opened.Id -Force }
  Clear-Left
  Remove-TestHook
}
if ($bad) { throw "THE CRASH: WRONG, $($bad -join '; ')" }
'THE CRASH: OK'
