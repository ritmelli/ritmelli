# A real native crash of the installed app, and what the app reads of it in the event log of Windows.
# clean_machine.ps1 calls it at its end, with its last install still there.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Exe)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$app = Split-Path $Exe
$pc = 'http://127.0.0.1:8799'
function Use-NewData([string]$Name) {
  $script:draft = "$env:RUNNER_TEMP\draft-$Name"
  $script:logs = "$script:draft\local\Ritmelli\logs"
  if (Test-Path $script:draft) { throw "$script:draft is not new" }
}
Use-NewData 'crash'
$script:bad = @()
$AccessViolation = 3221225477

Add-Type -Namespace Proof -Name Native -MemberDefinition @'
[DllImport("kernel32", SetLastError = true)] public static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
[DllImport("kernel32", SetLastError = true)] public static extern IntPtr CreateRemoteThread(IntPtr process, IntPtr security, IntPtr stack, IntPtr start, IntPtr argument, uint flags, IntPtr id);
[DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode)] public static extern IntPtr LoadLibraryW(string file);
[DllImport("kernel32", SetLastError = true, CharSet = CharSet.Ansi)] public static extern IntPtr GetProcAddress(IntPtr module, string name);
[DllImport("kernel32")] public static extern bool CloseHandle(IntPtr handle);
'@

function Check([string]$What, [bool]$Ok) {
  if ($Ok) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:bad += $What }
}

function Open-App {
  $before = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  try {
    $env:LOCALAPPDATA = (New-Item -ItemType Directory -Force "$draft\local").FullName
    $env:XDG_CACHE_HOME = (New-Item -ItemType Directory -Force "$draft\cache").FullName
    $p = Start-Process -FilePath $Exe -WorkingDirectory $app -PassThru
    $null = $p.Handle
  } finally { $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $before }
  $listener = Wait-Until 90 { $p.HasExited -or (Get-Listeners '127.0.0.1') }
  if ($p.HasExited -or -not $listener) { throw "the app did not listen; exited: $($p.HasExited)" }
  Write-Host "opened as pid $($p.Id)"
  $p
}

# The first read of an opening always writes the file of the bookmarks again.
function Wait-Read([datetime]$Since) {
  $file = "$logs\aftermath.json"
  $read = Wait-Until 90 { (Test-Path -LiteralPath $file) -and (Get-Item -LiteralPath $file).LastWriteTime -gt $Since -and (Select-String -LiteralPath $file -Pattern '"crashes"' -Quiet) }
  if (-not $read) { throw 'the reader wrote no bookmark in 90 s' }
  Start-Sleep 5
  Write-Host "aftermath.json: $((Get-Content -LiteralPath $file -Encoding UTF8) -join ' | ')"
}

function Close-App($Process) {
  $null = Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' }
  $null = Send-Command $pc 'shutdown' -Timeout 10
  if (-not $Process.WaitForExit(30000)) { throw 'the app did not close in 30 s' }
  Write-Host "closed with $($Process.ExitCode)"
}

# What the app that crashed left running: only what lives in its folder or uses the draft.
function Clear-Left {
  $left = @(Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like "$app\*" }) + @(Get-WebView2 "$draft\local\Ritmelli")
  foreach ($each in $left) { Write-Host "  still there after the crash: $($each.Name) $($each.ProcessId)"; Stop-Process -Id $each.ProcessId -Force -ErrorAction SilentlyContinue }
  $null = Wait-Until 15 { -not (Get-Listeners '127.0.0.1') }
}

function Read-Crashes {
  $raw = @(Get-Content -LiteralPath "$logs\diagnostics.jsonl" -Encoding UTF8 | Where-Object { $_ -match '"kind": "crash"' })
  $raw | ForEach-Object { Write-Host "  journal: $_" }
  @($raw | ForEach-Object { $_ | ConvertFrom-Json })
}

function Get-Logged([int]$Id) {
  Get-WinEvent -FilterHashtable @{ LogName = 'Application'; ProviderName = 'Application Error'; Id = 1000 } -ErrorAction SilentlyContinue |
    Where-Object { [Convert]::ToInt32((([xml]$_.ToXml()).Event.EventData.SelectNodes('*').Item(8).InnerText -replace '^0x', ''), 16) -eq $Id }
}

# A thread of the app starts at voz_usado of its voz.dll, with the address 1 for the voice.
function Invoke-Crash($Process) {
  $module = Wait-Until 10 { $Process.Refresh(); $Process.Modules | Where-Object ModuleName -eq 'voz.dll' }
  if (-not $module) { throw 'the app has no voz.dll loaded' }
  $mine = [Proof.Native]::LoadLibraryW($module.FileName)
  $offset = [Proof.Native]::GetProcAddress($mine, 'voz_usado').ToInt64() - $mine.ToInt64()
  $handle = [Proof.Native]::OpenProcess(0x1FFFFF, $false, $Process.Id)
  $start = [IntPtr]($module.BaseAddress.ToInt64() + $offset)
  $thread = [Proof.Native]::CreateRemoteThread($handle, [IntPtr]::Zero, [IntPtr]::Zero, $start, [IntPtr]1, 0, [IntPtr]::Zero)
  if ($thread -eq [IntPtr]::Zero) { throw "CreateRemoteThread: $([Runtime.InteropServices.Marshal]::GetLastWin32Error())" }
  $null = [Proof.Native]::CloseHandle($thread), [Proof.Native]::CloseHandle($handle)
  if (-not $Process.WaitForExit(90000)) { throw 'the app still runs 90 s after the crash' }
  Write-Host ('pid {0} died with 0x{1:X8}, voz_usado at offset 0x{2:x}' -f $Process.Id, $Process.ExitCode, $offset)
}

"Windows $((Get-CimInstance Win32_OperatingSystem).Version); $($env:USERNAME), administrator"
$wer = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting' -ErrorAction SilentlyContinue
"Windows Error Reporting: Disabled '$($wer.Disabled)', DontShowUI '$($wer.DontShowUI)'; WerSvc $((Get-Service WerSvc).Status) $((Get-Service WerSvc).StartType)"
"events 1000 of Application Error before: $(@(Get-WinEvent -FilterHashtable @{ LogName = 'Application'; ProviderName = 'Application Error'; Id = 1000 } -ErrorAction SilentlyContinue).Count)"

Set-TestHook
$opened = $null
try {
  "`n======== the first opening of all crashes before its first read"
  $opened = Open-App
  $id = $opened.Id
  Invoke-Crash $opened
  Check 'the app died with 0xC0000005' ($opened.ExitCode -eq -1073741819)
  Check 'there is no aftermath.json' (-not (Test-Path -LiteralPath "$logs\aftermath.json"))
  $logged = @(Wait-Until 60 { Get-Logged $id })
  Check "Windows logged $($logged.Count) event 1000 of the pid $id" ($logged.Count -eq 1)
  "  event at $($logged[0].TimeCreated.ToUniversalTime().ToString('o')); the journal was written at $((Get-Item -LiteralPath "$logs\diagnostics.jsonl").LastWriteTimeUtc.ToString('o'))"
  Clear-Left

  "`n======== the second opening tells it"
  $since = Get-Date
  $opened = Open-App
  Wait-Read $since
  $told = @(Read-Crashes)
  Check "one record: $($told.Count)" ($told.Count -eq 1)
  $one = $told[0]
  Check "process $($one.process), module $($one.module), opens $($one.opens)" ($one.process -eq 'app' -and $one.module -eq 'other' -and $one.opens -eq $true)
  Check "pid $($one.numbers.pid), and the app was $id" ($one.numbers.pid -eq $id)
  Check "exception $($one.numbers.exception)" ($one.numbers.exception -eq $AccessViolation)
  Close-App $opened

  "`n======== the third opening tells nothing more"
  $since = Get-Date
  $opened = Open-App
  Wait-Read $since
  Check "still one record: $(@(Read-Crashes).Count)" (@(Read-Crashes).Count -eq 1)
  Close-App $opened

  # The host of the runner puts the clock right again within seconds.
  Stop-Service vmictimesync, w32time -Force; "  w32time $((Get-Service w32time).Status), vmictimesync $((Get-Service vmictimesync -ErrorAction SilentlyContinue).Status)"
  foreach ($when in 'during', 'after') {
    "`n======== a new data folder: the clock goes 10 minutes back $when the run that crashes before its first read"
    Use-NewData "clock-$when"
    $opened = Open-App
    $id = $opened.Id
    $null = Set-Date (Get-Date).AddMinutes(-10)
    try {
      if ($when -eq 'after') { $null = Set-Date (Get-Date).AddMinutes(10) }
      else {
        $null = Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' }
      }
      Invoke-Crash $opened
      $logged = @(Wait-Until 60 { Get-Logged $id })
      if ($when -eq 'after') { $null = Set-Date (Get-Date).AddMinutes(-10) }
      Check "Windows logged $($logged.Count) event 1000 of the pid $id" ($logged.Count -eq 1)
      Check 'there is no aftermath.json' (-not (Test-Path -LiteralPath "$logs\aftermath.json"))
      $start = Get-Content -LiteralPath "$logs\diagnostics.jsonl" -Encoding UTF8 -TotalCount 1 | ConvertFrom-Json
      "  the run began at $($start.at); event at $($logged[0].TimeCreated.ToUniversalTime().ToString('o')); the journal was written at $((Get-Item -LiteralPath "$logs\diagnostics.jsonl").LastWriteTimeUtc.ToString('o')); now $((Get-Date).ToUniversalTime().ToString('o'))"
      $began = ([datetime]$start.at).ToUniversalTime(); $at = $logged[0].TimeCreated.ToUniversalTime()
      if ($when -eq 'during') { Check 'the crash has a time before the start of its run' ($at -lt $began.AddMinutes(-5)) }
      else { Check 'the crash has a time still to come' ($at -gt (Get-Date).ToUniversalTime().AddMinutes(5)) }
      Clear-Left
      $since = Get-Date
      $opened = Open-App
      Wait-Read $since
      $told = @(Read-Crashes)
      Check "one record, of the pid ${id}: $($told.Count), $($told[0].numbers.pid)" ($told.Count -eq 1 -and $told[0].numbers.pid -eq $id)
      Close-App $opened
    } finally { $null = Set-Date (Get-Date).AddMinutes(10) }
  }
  Use-NewData 'none'
  $logs = "$env:RUNNER_TEMP\draft-crash\local\Ritmelli\logs"

  $all = (Get-Content -LiteralPath "$logs\diagnostics.jsonl", "$logs\aftermath.json" -Encoding UTF8) -join "`n"
  $faults = @($all -split "`n" | Where-Object { $_ -match '"kind": "fault"' })
  $faults | ForEach-Object { "  fault: $($_.Substring(0, [math]::Min(500, $_.Length)))" }
  Check 'no fault of the aftermath' (@($faults | Where-Object { $_ -match 'aftermath\.' }).Count -eq 0)
  foreach ($word in $env:USERNAME, 'Program Files', 'S-1-5-', 'voz.dll', $env:COMPUTERNAME) { Check "'$word' is in neither file" (-not $all.Contains($word)) }
} finally {
  if ($opened -and -not $opened.HasExited) { Stop-Process -Id $opened.Id -Force -ErrorAction SilentlyContinue }
  Clear-Left
  Remove-TestHook
  Start-Service vmictimesync, w32time -ErrorAction SilentlyContinue
  if (Test-Path $logs) { '--- run.err'; Get-Content -LiteralPath "$logs\run.err" -Tail 25 -ErrorAction SilentlyContinue }
}
if ($script:bad) { $script:bad | ForEach-Object { "WRONG $_" }; throw 'THE CRASH: WRONG' }
'THE CRASH: OK'
exit 0
