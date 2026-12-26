# Item 3, on the installed app with --run and the source that sleeps: a resolve of 14 s, a search of 24 s and a download of 90 s.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build

function Open-Sleeping([string]$Name) {
  $script:draft = "$env:RUNNER_TEMP\draft-$Name"
  $script:source = (New-Item -ItemType Directory -Force "$draft\source").FullName
  $script:app = Open-App $exe $draft @{ PROOF_SOURCE = $source } @{ ArgumentList = '--run' }
  Start-Sleep 15
}
function Get-AppState { (Read-Events $pc | Where-Object Name -eq 'state' | Select-Object -First 1).Data.state }
# The requests that ended, by the clock of the source.
function Get-Asked {
  $asked = @(Get-ChildItem $source -Filter *.jsonl | ForEach-Object { Get-Content $_.FullName } | ForEach-Object { $_ | ConvertFrom-Json } | Sort-Object at)
  Write-Host "  the source: $(($asked | ForEach-Object { "$($_.op) $($_.took) s" }) -join ', ')"
  $asked
}
# The names of the threads of the app, read from outside by a tool that does not stop it.
function Get-ThreadNames {
  $ErrorActionPreference = 'Continue'
  $null = python -m pip install -q --disable-pip-version-check --target "$env:RUNNER_TEMP\spy" py-spy==0.4.1 2>&1
  $spy = (Get-ChildItem "$env:RUNNER_TEMP\spy" -Recurse -Filter py-spy.exe | Select-Object -First 1).FullName
  & $spy dump --nonblocking --pid $app.Id 2>&1 | ForEach-Object { if ("$_" -match '^Thread .*"(.+)"') { $Matches[1] } }
}

Write-Host "`n======== a resolve of 14 s, a search of 24 s and a download of 90 s"
Open-Sleeping 'source'
$names = @(Get-ThreadNames)
Check "the watch runs: one of the $($names.Count) threads is stall-watch" ($names -contains 'stall-watch')
$null = Send-Command $pc 'enqueue' @{ youtube_id = 'aaaaaaaaaaa'; title = 'one'; duration = 180 }
$search = Send-Later $draft 'search' '{"text":"two"}'
if (-not $search.WaitForExit(60000)) { throw 'the search did not answer in 60 s' }
$said = Get-Content "$draft\search.said" -Raw
Check "the search gave its hit: $said, $(Get-Content "$draft\search.txt" -Raw)" ($said -match '^200 2[4-9]\.')
$status = (Get-AppState).playback.status
Check "the resolve gave its stream: the deck is $status" ($status -eq 'playing')
$done = Wait-Until 120 { (Get-AppState).library | Where-Object { $_.downloads.status -contains 'done' } }
Check "the download ended, and the shelf has $(@($done.shelf).Count)" ($done -and @($done.shelf).Count -eq 1)
Start-Sleep 5
$asked = Get-Asked
foreach ($want in @(@('resolve', 14), @('search', 24), @('download', 90))) {
  $op, $least = $want
  $took = @($asked | Where-Object op -eq $op | ForEach-Object took)
  Check "$op took $($took -join ', ') s" ($took.Count -and $took[0] -ge $least -and $took[0] -lt $least + 1)
}
$null = Close-App $app
$stalls = @(Read-Stalls $draft)
Check "stalls in the journal: $($stalls.Count)" ($stalls.Count -eq 0)

foreach ($how in 'shutdown', 'window') {
  Write-Host "`n======== closed by $how in the middle of a search of 24 s"
  Open-Sleeping $how
  $search = Send-Later $draft 'search' '{"text":"two"}'
  Start-Sleep 5
  Check 'the search still waits' (-not $search.HasExited)
  $took = Close-App $app $how
  Check "the close waited $took s for the search" ($took -gt 12 -and $took -lt 30)
  $null = Get-Asked
  $stalls = @(Read-Stalls $draft)
  Check "stalls in the journal: $($stalls.Count)" ($stalls.Count -eq 0)
}
Finish 'ITEM 3'
