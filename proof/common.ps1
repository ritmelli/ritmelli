# What the scripts of the throwaway proof share. Dot-source it: it dot-sources installer\e2e\test_build.ps1.
$ErrorActionPreference = 'Stop'
$Head = 'fcec3366ea228c61fd86a5a82c8921df575e2739'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$pc = 'http://127.0.0.1:8799'
$app = "$env:ProgramFiles\Ritmelli"
$exe = "$app\ritmelli.exe"
$script:bad = @()

function Say([string]$What) { Write-Host "$((Get-Date).ToUniversalTime().ToString('HH:mm:ss.fff')) $What" }
function Check([string]$What, [bool]$Ok) { if ($Ok) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:bad += $What } }

# A new data folder: the app that opens on it never ran before.
function Set-Draft([string]$Name) {
  $script:draft = "$env:RUNNER_TEMP\draft-$Name"
  $script:journal = "$draft\local\Ritmelli\logs\diagnostics.jsonl"
  $script:marks = "$draft\local\Ritmelli\logs\aftermath.json"
  Say "the data folder of the app is $draft, there already: $(Test-Path -LiteralPath $draft)"
}

function Read-Told {
  if ($journal -and (Test-Path -LiteralPath $journal)) { Get-Content -LiteralPath $journal -Encoding UTF8 | Where-Object { $_ } | ForEach-Object { try { $_ | ConvertFrom-Json } catch { } } }
}
# with the comma, one record is a list of one too: Windows PowerShell gives no Count to a single object
function Get-Faults([string]$Process) { , @(Read-Told | Where-Object { $_.kind -eq 'fault' -and $_.process -eq $Process }) }
function Get-Reasons([string]$Like) { , @(Read-Told | Where-Object { $_.kind -eq 'reason' -and $_.code -like $Like }) }
function Show([string]$What, $Records) { foreach ($each in $Records) { Write-Host "  ${What}: $($each | ConvertTo-Json -Compress -Depth 12)" } }

function Open-App {
  $local, $cache = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  try {
    $env:LOCALAPPDATA = (New-Item -ItemType Directory -Force "$draft\local").FullName
    $env:XDG_CACHE_HOME = (New-Item -ItemType Directory -Force "$draft\cache").FullName
    $p = Start-Process -FilePath $exe -WorkingDirectory $app -PassThru
    $null = $p.Handle
  } finally { $env:LOCALAPPDATA = $local; $env:XDG_CACHE_HOME = $cache }
  $listener = Wait-Until 90 { Get-Listeners '127.0.0.1' | Select-Object -First 1 }
  if (-not $listener -or $listener.OwningProcess -ne $p.Id) { throw "pid $($p.Id) does not listen on 8799; exited: $($p.HasExited)" }
  Say "opened $((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion) as pid $($p.Id)"
  $p
}

# The first read of an opening always writes the file of the bookmarks, and the reader of the update task is its last one.
function Wait-Read($App) {
  $read = Wait-Until 120 { (Test-Path -LiteralPath $marks) -and (Get-Item -LiteralPath $marks).LastWriteTime -gt $App.StartTime -and (Select-String -LiteralPath $marks -Pattern '"updater"' -Quiet) }
  if (-not $read) { throw 'the readers wrote no bookmark in 120 s' }
  Start-Sleep 4
  Say "read, $([math]::Round(((Get-Item -LiteralPath $marks).LastWriteTime - $App.StartTime).TotalSeconds, 1)) s after its start; aftermath.json: $((Get-Content -LiteralPath $marks -Encoding UTF8) -join ' | ')"
}

function Close-App($App) {
  $null = Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' }
  Say 'asks it to close'
  $null = Send-Command $pc 'shutdown' -Timeout 10
  if (-not $App.WaitForExit(60000)) { Stop-Process -Id $App.Id -Force; throw 'the app did not exit in 60 s' }
  Say "closed with $($App.ExitCode)"
}

# The app opens, reads, closes. What the journal holds then is what this opening and those before it told.
function Invoke-Opening([string]$What) {
  Say "== $What"
  $p = Open-App
  Wait-Read $p
  Close-App $p
  Check "${What}: no reader broke" (-not @(Read-Told | Where-Object where -like 'aftermath.*'))
  $p.Id
}

function Test-Private([string]$What, [string[]]$More = @()) {
  $text = (Get-Content -LiteralPath $journal -Raw -Encoding UTF8) + (Get-Content -LiteralPath $marks -Raw -Encoding UTF8)
  $words = @($env:USERNAME, $env:COMPUTERNAME, 'Program Files', ':\') + $More | Where-Object { $_ } | Select-Object -Unique
  $found = @($words | Where-Object { $text.IndexOf($_, [StringComparison]::OrdinalIgnoreCase) -ge 0 })
  Check "${What}: none of $($words.Count) texts, of the user, the PC, a folder and the error, is in the journal or in aftermath.json: $($found -join ' ; ')" (-not $found)
}

# Whoever opens the file to read it from now on is in the security log of Windows.
function Set-Audit([string]$File) {
  $null = & "$env:SystemRoot\System32\auditpol.exe" /set '/subcategory:{0CCE921D-69AE-11D9-BED3-505054503030}' /success:enable
  $acl = [IO.File]::GetAccessControl($File, [Security.AccessControl.AccessControlSections]::Audit)
  $everyone = New-Object Security.Principal.SecurityIdentifier 'S-1-1-0'
  $acl.AddAuditRule((New-Object Security.AccessControl.FileSystemAuditRule $everyone, 'ReadData', 'Success'))
  [IO.File]::SetAccessControl($File, $acl)
}
function Get-Reads([int]$Id, [datetime]$Since, [string]$Like) {
  , @(Get-WinEvent -FilterHashtable @{ LogName = 'Security'; Id = 4663; StartTime = $Since } -ErrorAction SilentlyContinue |
    Where-Object { $_.Properties[6].Value -like $Like -and [int64]$_.Properties[10].Value -eq $Id } | ForEach-Object { Split-Path $_.Properties[6].Value -Leaf })
}

# Each record of asyncio in the last run of the journal, whole as the journal has it, where it came among the other
# records of the run, and what the same error left in run.err, which stays on the PC.
function Show-Asyncio([string]$What) {
  $lines = @(Get-Content -LiteralPath $journal -Encoding UTF8 | Where-Object { $_ })
  $from = 0
  for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i].StartsWith('{"kind": "start"')) { $from = $i } }
  $run = @($lines[$from..($lines.Count - 1)])
  $mine = @($run | Where-Object { $_ -match '"where": "asyncio"' })
  Write-Host "  ASYNCIO ${What}: $($mine.Count) in this run"
  foreach ($line in $run) { $r = try { $line | ConvertFrom-Json } catch { $null }; Write-Host "    $($r.at) up $($r.up) $($r.kind) $($r.process) $($r.where)$($r.code)$($r.cause) opens $($r.opens)" }
  foreach ($line in $mine) { Write-Host "  ASYNCIO RECORD ${What}: $line" }
  if ($mine) {
    try {
      $err = @(Get-Content -LiteralPath "$draft\local\Ritmelli\logs\run.err" -Encoding UTF8)
      $hit = @($err | Select-String -Pattern 'Exception in callback|never retrieved|Accept failed|Fatal|Error on transport|handle:' | Select-Object -First 1)
      $from = if ($hit) { $hit[0].LineNumber - 1 } else { [math]::Max(0, $err.Count - 40) }
      $err | Select-Object -Skip $from -First 40 | ForEach-Object { Write-Host "    run.err: $_" }
    } catch { Write-Host "    run.err was not read: $_" }
  }
  $script:asyncio += $mine.Count
}
$script:asyncio = 0

function Complete-Proof([string]$Name) {
  Write-Host '--- the journal, by kind'
  Read-Told | Group-Object { "$($_.kind) $($_.process) $($_.where)$($_.code)" } | ForEach-Object { Write-Host "  $($_.Count) $($_.Name)" }
  foreach ($each in $script:bad) { Write-Host "WRONG $each" }
  Write-Host "${Name}: $(if ($script:bad) { 'FAIL' } else { 'PASS' })"
  if ($script:bad) { exit 1 }
  exit 0
}
