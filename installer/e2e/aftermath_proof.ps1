# Throwaway proof: the app of the Build of this PR reads what a real round of the update task left.
# same: one fault through two reads, 600 s apart. offline: a round with no network, then another error before the second read.
# hang: the app closes while its read of the state is held by an oplock nobody answers.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][ValidateSet('same', 'offline', 'hang')][string]$Case)
. "$PSScriptRoot\test_build.ps1"
$pc = 'http://127.0.0.1:8799'
$script:bad = @()
$draft = Join-Path $env:RUNNER_TEMP "draft-$Case"
$journal = "$draft\local\Ritmelli\logs\diagnostics.jsonl"

function Say([string]$What) { Write-Host "$((Get-Date).ToUniversalTime().ToString('HH:mm:ss.fff')) $What" }
function Check([string]$What, [bool]$Ok) { if ($Ok) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:bad += $What } }

function Read-Told {
  if (Test-Path -LiteralPath $journal) { @(Get-Content -LiteralPath $journal -Encoding UTF8 | Where-Object { $_ } | ForEach-Object { try { $_ | ConvertFrom-Json } catch { } }) }
}
function Get-Updater { @(Read-Told | Where-Object { $_.kind -eq 'fault' -and $_.process -eq 'updater' }) }
function Show([string]$What, $Record) { Write-Host "  $What $($Record | ConvertTo-Json -Compress -Depth 12)" }

function Open-App([string]$Exe) {
  $local, $cache = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  try {
    $env:LOCALAPPDATA = (New-Item -ItemType Directory -Force "$draft\local").FullName
    $env:XDG_CACHE_HOME = (New-Item -ItemType Directory -Force "$draft\cache").FullName
    $p = Start-Process -FilePath $Exe -WorkingDirectory (Split-Path $Exe) -PassThru
    $null = $p.Handle
  } finally { $env:LOCALAPPDATA = $local; $env:XDG_CACHE_HOME = $cache }
  $listener = Wait-Until 90 { Get-Listeners '127.0.0.1' | Select-Object -First 1 }
  if (-not $listener -or $listener.OwningProcess -ne $p.Id) { throw "pid $($p.Id) does not listen on 8799; exited: $($p.HasExited)" }
  Say "opened $Exe as pid $($p.Id), listening $([math]::Round(((Get-Date) - $p.StartTime).TotalSeconds, 1)) s after its start"
  $p
}
function Get-Age($App) { ((Get-Date) - $App.StartTime).TotalSeconds }

function Close-App($App) {
  $null = Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' }
  $clock = [Diagnostics.Stopwatch]::StartNew()
  $null = Send-Command $pc 'shutdown' -Timeout 10
  if (-not $App.WaitForExit(60000)) { Stop-Process -Id $App.Id -Force; throw 'the app did not exit in 60 s' }
  Say "closed in $([math]::Round($clock.Elapsed.TotalSeconds, 2)) s, exit code $($App.ExitCode)"
  Check "the app exits with 0" ($App.ExitCode -eq 0)
  $end = @(Read-Told)[-1]
  Check "the journal ends with its last line: $($end.kind) $($end.cause), lost $($end.lost)" ($end.kind -eq 'end' -and $end.cause -eq 'closed')
}

# One round of the update task itself, as SYSTEM, and the state it leaves.
function Invoke-Round([string]$Manifest) {
  New-ItemProperty -LiteralPath $HookKey -Name Manifesto -Value $Manifest -Force | Out-Null
  $task = $Tasks[0].TrimStart('\')
  $null = Enable-ScheduledTask -TaskName $task
  $asked = Get-Date
  Start-ScheduledTask -TaskName $task
  $done = Wait-Until 90 { Get-ScheduledTaskInfo -TaskName $task | Where-Object { $_.LastRunTime -ge $asked.AddSeconds(-2) -and $_.LastTaskResult -notin 267009, 267011 } }
  $null = Disable-ScheduledTask -TaskName $task
  if (-not $done) { throw 'the round still runs after 90 s' }
  $text = Get-Content -LiteralPath $state -Raw -Encoding UTF8
  Say "a round of '$task' against $Manifest exited with $($done.LastTaskResult); its state: $(($text -replace '\s*\r?\n\s*', ' '))"
  ($text | ConvertFrom-Json).fault
}

function Set-Audit([string]$Folder) {
  $null = & "$env:SystemRoot\System32\auditpol.exe" /set '/subcategory:{0CCE921D-69AE-11D9-BED3-505054503030}' /success:enable
  Say "auditpol exited with $LASTEXITCODE"
  $sections = [Security.AccessControl.AccessControlSections]::Audit
  $acl = [IO.Directory]::GetAccessControl($Folder, $sections)
  $everyone = New-Object Security.Principal.SecurityIdentifier 'S-1-1-0'
  $acl.AddAuditRule((New-Object Security.AccessControl.FileSystemAuditRule $everyone, 'ReadData', 'ContainerInherit, ObjectInherit', 'None', 'Success'))
  [IO.Directory]::SetAccessControl($Folder, $acl)
}

# The reads of the state by the app, as Windows logged them.
function Get-Reads($App) {
  $events = Get-WinEvent -FilterHashtable @{ LogName = 'Security'; Id = 4663; StartTime = $App.StartTime } -ErrorAction SilentlyContinue |
    Where-Object { $_.Properties[6].Value -like '*\estado.json' -and [int64]$_.Properties[10].Value -eq $App.Id } | Sort-Object TimeCreated
  @($events | ForEach-Object { [math]::Round(($_.TimeCreated - $App.StartTime).TotalSeconds, 1) })
}

function Test-Private {
  $text = Get-Content -LiteralPath $journal -Raw -Encoding UTF8
  $found = @('127.0.0.1:8765', 'manifest.json', 'offline-secret', 'nome-secreto', $env:USERNAME, $env:COMPUTERNAME | Where-Object { $text -like "*$_*" })
  Check "nothing of the text of the error, of the user or of the PC in the journal: $($found -join ', ')" (-not $found)
}

function Test-Read($Fault, [string]$Type, [bool]$Opens, $Left) {
  Check "process updater, where $($Fault.where), type $($Fault.fault.type), opens $($Fault.opens)" ($Fault.fault.type -eq $Type -and $Fault.opens -eq $Opens -and $Fault.where -eq $Left.where)
  $same = ($Fault.fault | ConvertTo-Json -Compress -Depth 12) -eq ($Left.fault | ConvertTo-Json -Compress -Depth 12)
  Check 'its type, lines, causes and numbers are the ones the round left' $same
}

if ($Case -eq 'hang') {
  Add-Type -TypeDefinition @'
using System; using System.ComponentModel; using System.Runtime.InteropServices; using Microsoft.Win32.SafeHandles;
public static class Oplock {
  [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)] static extern SafeFileHandle CreateFileW(string n, uint a, uint s, IntPtr p, uint d, uint f, IntPtr t);
  [DllImport("kernel32.dll", SetLastError = true)] static extern bool DeviceIoControl(SafeFileHandle h, uint c, IntPtr i, int il, IntPtr o, int ol, IntPtr r, IntPtr v);
  [DllImport("kernel32.dll", SetLastError = true)] static extern IntPtr CreateEventW(IntPtr p, bool m, bool i, string n);
  [DllImport("kernel32.dll")] static extern uint WaitForSingleObject(IntPtr h, uint ms);
  static SafeFileHandle file; static IntPtr signal;
  public static int Hold(string path) {
    file = CreateFileW(path, 0x80000000, 7, IntPtr.Zero, 3, 0x40000000, IntPtr.Zero);
    if (file.IsInvalid) throw new Win32Exception(Marshal.GetLastWin32Error());
    signal = CreateEventW(IntPtr.Zero, true, false, null);
    IntPtr over = Marshal.AllocHGlobal(32);
    for (int n = 0; n < 32; n++) Marshal.WriteByte(over, n, 0);
    Marshal.WriteIntPtr(over, 24, signal);
    DeviceIoControl(file, 0x00090008, IntPtr.Zero, 0, IntPtr.Zero, 0, IntPtr.Zero, over);
    return Marshal.GetLastWin32Error();
  }
  public static bool Asked() { return WaitForSingleObject(signal, 0) == 0; }
}
'@
  $exe = (Resolve-Path $Build).Path
  $state = Join-Path (Split-Path $exe) 'atualizacao\estado.json'
  $null = New-Item -ItemType Directory -Force (Split-Path $state)
  [IO.File]::WriteAllText($state, '{"estado": "parado"}')
  $code = [Oplock]::Hold($state)
  Check "the batch oplock is held: $code, pending" ($code -eq 997)
  $app = Open-App $exe
  Check "nothing asked for the state before the first read, $([math]::Round((Get-Age $app), 1)) s after the start" (-not [Oplock]::Asked())
  $asked = Wait-Until 60 { [Oplock]::Asked() }
  Say "the open of the state is held since $([math]::Round((Get-Age $app), 1)) s after the start"
  Check 'the read of the app hangs' ([bool]$asked)
  Start-Sleep 5
  Check 'the read told nothing 5 s later: it still hangs' (-not @(Read-Told | Where-Object where -eq 'aftermath.updater'))
  Close-App $app
} else {
  $info, $setup = Get-Build $Build
  Set-TestHook
  New-ItemProperty -LiteralPath $HookKey -Name SoHttps -PropertyType DWord -Value 0 -Force | Out-Null
  Install $setup 0 "$env:RUNNER_TEMP\setup.log"
  $null = Disable-ScheduledTask -TaskName $Tasks[0].TrimStart('\')
  $where = (Get-ItemProperty -LiteralPath $Is1).InstallLocation.TrimEnd('\')
  $exe, $state = "$where\ritmelli.exe", "$where\atualizacao\estado.json"
  Say "installed $exe $($info.version), commit $($info.commit), sha256 $((Get-FileHash -LiteralPath $exe).Hash)"
  $null = New-Item -ItemType Directory -Force (Split-Path $state)
  try { Set-Audit (Split-Path $state) } catch { Say "no audit: $_" }
  $served = New-Item -ItemType Directory -Force "$env:RUNNER_TEMP\served"
  $server = Start-Process python -ArgumentList '-m', 'http.server', '8765', '--bind', '127.0.0.1', '--directory', "`"$served`"" -WindowStyle Hidden -PassThru
  if (-not (Wait-Until 20 { Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue })) { throw 'no server on 8765' }
  $missing = 'http://127.0.0.1:8765/nome-secreto/manifest.json'
  $first = if ($Case -eq 'same') { Invoke-Round $missing } else { Invoke-Round 'https://offline-secret.invalid/manifest.json' }
  $app = Open-App $exe
  $null = Wait-Until 60 { Get-Updater }
  $told = @(Get-Updater)
  Say "$($told.Count) fault of the updater $([math]::Round((Get-Age $app), 1)) s after the start"
  $told | ForEach-Object { Show 'told' $_ }
  Check "one fault after the first read, up $($told[0].up)" ($told.Count -eq 1 -and $told[0].up -ge 20 -and $told[0].up -lt 45)
  if ($Case -eq 'same') { Test-Read $told[0] 'HTTPError' $true $first } else { Test-Read $told[0] 'URLError' $false $first }
  if ($Case -eq 'offline') { $second = Invoke-Round $missing }
  $until = $told[0].up + 612
  Start-Sleep -Seconds ([math]::Max(0, $until - (Get-Age $app)))
  $told = @(Get-Updater)
  Say "$($told.Count) faults of the updater $([math]::Round((Get-Age $app), 1)) s after the start"
  $reads = @(Get-Reads $app)
  Say "Windows logged reads of the state by pid $($app.Id) at $($reads -join ' s, ') s after its start"
  if ($Case -eq 'same') {
    Check 'the second read added none' ($told.Count -eq 1)
    Check 'the app did read the state twice, 600 s apart' ($reads.Count -ge 2 -and [math]::Abs($reads[-1] - $reads[0] - 600) -lt 3)
  } else {
    $told | Select-Object -Skip 1 | ForEach-Object { Show 'told' $_ }
    Check "the second read told the other error, $([math]::Round($told[-1].up - $told[0].up, 1)) s after the first" ($told.Count -eq 2 -and [math]::Abs($told[-1].up - $told[0].up - 600) -lt 3)
    Test-Read $told[-1] 'HTTPError' $true $second
  }
  Check 'no read broke' (-not @(Read-Told | Where-Object where -eq 'aftermath.updater'))
  Close-App $app
  Test-Private
  $server | Stop-Process -Force -ErrorAction SilentlyContinue
}
Write-Host "--- the journal, by kind"
Read-Told | Group-Object { "$($_.kind) $($_.process) $($_.where)$($_.code)" } | ForEach-Object { Write-Host "  $($_.Count) $($_.Name)" }
if ($script:bad) { $script:bad | ForEach-Object { Write-Host "WRONG $_" }; Write-Host "CASE ${Case}: WRONG"; exit 1 }
Write-Host "CASE ${Case}: OK"
exit 0
