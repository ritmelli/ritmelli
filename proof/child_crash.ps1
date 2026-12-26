# A source that the installed app opened crashes, then the app itself, and the next openings write each crash once.
# Only on a PC to throw away, as an administrator.
param([Parameter(Mandatory)][string]$Exe)
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$app, $pc, $bad, $data = (Split-Path $Exe), 'http://127.0.0.1:8799', @(), "$env:RUNNER_TEMP\crash-$([guid]::NewGuid())"
$journal, $marks = "$data\local\Ritmelli\logs\diagnostics.jsonl", "$data\local\Ritmelli\logs\aftermath.json"
$AccessViolation = 3221225477
Add-Type -Namespace Proof -Name Native -MemberDefinition @'
[DllImport("kernel32", SetLastError = true)] public static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
[DllImport("kernel32", SetLastError = true)] public static extern IntPtr CreateRemoteThread(IntPtr process, IntPtr security, IntPtr stack, IntPtr start, IntPtr argument, uint flags, IntPtr id);
[DllImport("kernel32", CharSet = CharSet.Unicode)] public static extern IntPtr LoadLibraryW(string file);
[DllImport("kernel32", CharSet = CharSet.Ansi)] public static extern IntPtr GetProcAddress(IntPtr module, string name);
'@
function Check([string]$What, [bool]$Ok) { if ($Ok) { "ok    $What" } else { "WRONG $What"; $script:bad += $What } }
function Read-Records([string]$Kind) {
  $lines = @(Get-Content $journal -Encoding UTF8 | Where-Object { $_ -match "`"kind`": `"$Kind`"" })
  $lines | ForEach-Object { Write-Host "  $_" }
  $lines | ForEach-Object { $_ | ConvertFrom-Json }
}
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
  Start-Sleep 3
}
function Close-App {
  $sent = Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' }
  if (-not $sent) { throw 'the app took no command in 60 s' }
  $null = Send-Command $pc 'shutdown' -Timeout 10
  if (-not $opened.WaitForExit(30000)) { throw 'the app did not close in 30 s' }
}
function Start-Thread([int]$Id, [IntPtr]$Start) {
  $process, $none = [Proof.Native]::OpenProcess(0x1FFFFF, $false, $Id), [IntPtr]::Zero
  if ([Proof.Native]::CreateRemoteThread($process, $none, $none, $Start, [IntPtr]1, 0, $none) -eq $none) { throw "no thread: $([Runtime.InteropServices.Marshal]::GetLastWin32Error())" }
  if (-not (Wait-Until 90 { $left = Get-Process -Id $Id -ErrorAction SilentlyContinue; -not $left -or $left.HasExited })) { throw "$Id still runs 90 s after the crash" }
}
function Test-Logged([int]$Id) {
  $find = { Get-WinEvent -FilterHashtable @{ LogName = 'Application'; ProviderName = 'Application Error'; Id = 1000 } -ErrorAction SilentlyContinue |
      Where-Object { [Convert]::ToInt32(([xml]$_.ToXml()).Event.EventData.SelectNodes('*').Item(8).InnerText, 16) -eq $Id } }
  $null = Wait-Until 60 $find
  Start-Sleep 3
  $logged = @(& $find)
  Check "events 1000 of the pid ${Id}: $($logged.Count)" ($logged.Count -eq 1)
  "  its texts, but the paths: $(@(([xml]$logged[0].ToXml()).Event.EventData.SelectNodes('*') | ForEach-Object InnerText | Where-Object { $_ -notmatch '\\' }) -join ' | ')"
}
function Test-Crash($One, [string]$Process, [int]$Id, [bool]$Opens) {
  Check "a crash of $Process, pid $Id, 3221225477, other, opens $Opens" ($One.process -eq $Process -and $One.numbers.pid -eq $Id -and $One.numbers.exception -eq $AccessViolation -and $One.module -eq 'other' -and $One.opens -eq $Opens)
}
# What the crash of the app left running, only from its folder or on its data.
function Clear-Left {
  @(Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like "$app\*" }) + @(Get-WebView2 "$data\local\Ritmelli") | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
"Windows $((Get-CimInstance Win32_OperatingSystem).Version), the app $((Get-Item $Exe).VersionInfo.ProductVersion)"
Set-TestHook
try {
  "`n== a source crashes, at an address that does not exist"
  Open-App
  Check 'no crash in the journal yet' (-not @(Read-Records crash))
  $sources = @(Get-CimInstance Win32_Process -Filter "ParentProcessId = $($opened.Id)" | Where-Object CommandLine -match ' --source ')
  $source = [int]$sources[0].ProcessId
  "  the app is $($opened.Id), its sources are $($sources.ProcessId -join ', ')"
  Start-Thread $source ([IntPtr]16)
  Test-Logged $source
  Check 'the app is still open' (-not $opened.HasExited)
  $child = @(Read-Records child)
  Check "one child record, of source, pid $source, exit 3221225477, opens True" ($child.Count -eq 1 -and $child[0].process -eq 'source' -and $child[0].numbers.pid -eq $source -and $child[0].numbers.exit -eq $AccessViolation -and $child[0].opens -eq $true)
  Close-App

  "`n== the next opening writes it, and the app crashes, at voz_usado of voz.dll with the address 1"
  Open-App
  $told = @(Read-Records crash)
  Check "crashes: $($told.Count)" ($told.Count -eq 1)
  Test-Crash $told[0] 'source' $source $false
  $id = $opened.Id
  $dll = Wait-Until 10 { $opened.Refresh(); $opened.Modules | Where-Object ModuleName -eq 'voz.dll' }
  $mine = [Proof.Native]::LoadLibraryW($dll.FileName)
  Start-Thread $id ([IntPtr]([Proof.Native]::GetProcAddress($mine, 'voz_usado').ToInt64() - $mine.ToInt64() + $dll.BaseAddress.ToInt64()))
  Test-Logged $id
  Clear-Left

  "`n== the next opening writes that one, and the one after it nothing more"
  foreach ($n in 1, 2) {
    Open-App
    Close-App
    $told = @(Read-Records crash)
    Check "crashes: $($told.Count)" ($told.Count -eq 2)
    Test-Crash $told[0] 'source' $source $false
    Test-Crash $told[1] 'app' $id $true
  }
  "  aftermath.json: $((Get-Content $marks) -join ' ')"
  $all = (Get-Content $journal, $marks -Encoding UTF8) -join "`n"
  $found = @($env:USERNAME, $env:COMPUTERNAME, 'Program Files', 'S-1-5-', 'voz.dll' | Where-Object { $all.Contains($_) })
  Check "no name of the user or the PC, folder, account or voz.dll in the $($all.Length) characters of both files" (-not $found)
  Check 'no fault of aftermath' (-not ($all -split "`n" | Where-Object { $_ -match '"kind": "fault"' -and $_ -match 'aftermath' }))
} finally {
  if ($opened -and -not $opened.HasExited) { Stop-Process -Id $opened.Id -Force }
  Clear-Left
  Remove-TestHook
}
if ($bad) { throw "THE CRASH: WRONG, $($bad -join '; ')" }
'THE CRASH: OK'
