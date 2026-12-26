# What the scripts of the card share. The build, the silent setup, the hook and the tools are those of installer/e2e.
$ErrorActionPreference = 'Stop'
$Head = '8da15edef735e0b54586ea9458201d1f815db7b9'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$root = (Resolve-Path "$PSScriptRoot\..").Path
$pc = 'http://127.0.0.1:8799'
$app = "$env:ProgramFiles\Ritmelli"
$exe = "$app\ritmelli.exe"
$script:bad = @()

function Say([string]$What) { Write-Host "$((Get-Date).ToUniversalTime().ToString('HH:mm:ss')) $What" }
function Check([string]$What, [bool]$Ok) { if ($Ok) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:bad += $What } }

# The tree of the build is the one of the head, but for these scripts and the line that calls each one in a job.
function Test-Tree {
  $ErrorActionPreference = 'Continue'
  $null = git -C $root fetch -q --depth=1 origin $Head 2>&1
  $others = git -C $root diff --name-only $Head HEAD | Where-Object { $_ -notmatch '^(proof/|installer/e2e/(clean_machine|machine_setup|tasks)\.ps1$|tools/mutation/mutate\.py$)' }
  Check "the tree is the one of $Head but for the files of the proof: $others" ($LASTEXITCODE -eq 0 -and -not $others)
}

# A new data folder: the app that opens on it never ran before.
function Set-Draft([string]$Name) {
  $script:draft = "$env:RUNNER_TEMP\draft-$Name"
  $script:journal = "$draft\local\Ritmelli\logs\diagnostics.jsonl"
  $script:marks = "$draft\local\Ritmelli\logs\aftermath.json"
}
function Read-Told {
  if (Test-Path -LiteralPath $journal) { Get-Content -LiteralPath $journal -Encoding UTF8 | Where-Object { $_ } | ForEach-Object { try { $_ | ConvertFrom-Json } catch { } } }
}
# with the comma, one record is a list of one too: Windows PowerShell gives no Count to a single object
function Get-Faults([string]$Process) { , @(Read-Told | Where-Object { $_.kind -eq 'fault' -and $_.process -eq $Process }) }
function Get-Reasons([string]$Like) { , @(Read-Told | Where-Object { $_.kind -eq 'reason' -and $_.code -like $Like }) }
function Show($Records) { foreach ($each in $Records) { Write-Host "  told: $($each | ConvertTo-Json -Compress -Depth 12)" } }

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
  $null = Send-Command $pc 'shutdown' -Timeout 10
  if (-not $App.WaitForExit(60000)) { Stop-Process -Id $App.Id -Force; throw 'the app did not exit in 60 s' }
}
# The app opens, reads, closes. What the journal holds then is what this opening and those before it told.
function Invoke-Opening([string]$What) {
  $p = Open-App
  Say "== ${What}: $((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion), pid $($p.Id)"
  Wait-Read $p
  Close-App $p
  Check "${What}: no reader broke, and the app exited with $($p.ExitCode)" (-not @(Read-Told | Where-Object where -like 'aftermath.*') -and $p.ExitCode -eq 0)
  $p.Id
}

function Test-Private([string]$What, [string[]]$More = @()) {
  $text = (Get-Content -LiteralPath $journal -Raw -Encoding UTF8) + (Get-Content -LiteralPath $marks -Raw -Encoding UTF8)
  $words = @($env:USERNAME, $env:COMPUTERNAME, 'Program Files', ':\') + $More | Where-Object { $_ } | Select-Object -Unique
  $found = @($words | Where-Object { $text.IndexOf($_, [StringComparison]::OrdinalIgnoreCase) -ge 0 })
  Check "${What}: none of $($words.Count) texts, of the user, the PC, a folder and the error, is in the journal or in aftermath.json: $($found -join ' ; ')" (-not $found)
}

function Complete-Proof([string]$Name) {
  Write-Host "the last journal: $((Read-Told | Group-Object { "$($_.kind) $($_.process) $($_.where)$($_.code)" } | ForEach-Object { "$($_.Count) $($_.Name)" }) -join '; ')"
  foreach ($each in $script:bad) { Write-Host "WRONG $each" }
  Write-Host "${Name}: $(if ($script:bad) { 'FAIL' } else { 'PASS' })"
  exit ([int][bool]$script:bad)
}
