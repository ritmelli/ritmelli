# Item 3, on the installed app of the head with --run and the source that sleeps: 14 s in a resolve, 24 s in a search and 90 s in a download.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build

# What the source did, by its own clock.
function Get-Asked([string]$Folder) {
  $lines = @(Get-ChildItem -LiteralPath $Folder -Filter '*.jsonl' | ForEach-Object { Get-Content -LiteralPath $_.FullName -Encoding UTF8 } | ForEach-Object { $_ | ConvertFrom-Json } | Sort-Object at)
  foreach ($b in @($lines | Where-Object what -eq 'began')) {
    $e = $lines | Where-Object { $_.what -eq 'ended' -and $_.pid -eq $b.pid -and $_.op -eq $b.op -and $_.at -ge $b.at } | Select-Object -First 1
    [pscustomobject]@{ Op = $b.op; Began = $b.at; Took = $(if ($e) { [math]::Round($e.at - $b.at, 1) }) }
  }
}
function Show-Asked($Asked) {
  foreach ($a in $Asked) { Write-Host "  source: $($a.Op) began at $([math]::Round($a.Began - @($Asked)[0].Began, 1)) s, $(if ($null -eq $a.Took) { 'did not end' } else { "took $($a.Took) s" })" }
}
function Get-AppState { (Read-Events $pc | Where-Object Name -eq 'state' | Select-Object -First 1).Data.state }

Write-Host "`n======== 3a: a resolve of 14 s, a search of 24 s and a download of 90 s"
$draft = "$env:RUNNER_TEMP\draft-source"
$source = (New-Item -ItemType Directory -Force "$draft\source").FullName
$app = Open-App $exe $draft @{ PROOF_SOURCE = $source } '--run'
Start-Sleep 15
Show-Threads $app
Check 'the watch runs' ([bool]($script:seen -match 'stall-watch'))
$queued = Send-Command $pc 'enqueue' @{ youtube_id = 'aaaaaaaaaaa'; title = 'one'; duration = 180 }
Say "enqueue answered $($queued.StatusCode): $($queued.Content)"
$search = Send-Later $draft 'search' '{"text":"two"}'
if (-not $search.WaitForExit(60000)) { throw 'the search did not answer in 60 s' }
$said = Get-Content -LiteralPath "$draft\search.said" -Raw
Say "the search answered: $said, $(Get-Content -LiteralPath "$draft\search.txt" -Raw)"
Check 'the search gave its hit' ($said -match '^200 2[4-9]\.')
$state = Get-AppState
Say "the deck: $($state.playback | ConvertTo-Json -Compress -Depth 6)"
Check "the resolve gave its stream: the deck is $($state.playback.status)" ($state.playback.status -eq 'playing')
$done = Wait-Until 120 { $s = Get-AppState; if (@($s.library.downloads | Where-Object status -eq 'done').Count) { $s } }
Say "downloads: $($done.library.downloads | ConvertTo-Json -Compress -Depth 6); on the shelf: $(@($done.library.shelf).Count)"
Check 'the download ended on the shelf' ([bool]$done)
Start-Sleep 5
$asked = @(Get-Asked $source)
Show-Asked $asked
foreach ($each in @(@('resolve', 14), @('search', 24), @('download', 90))) {
  $op, $least = $each
  $took = @($asked | Where-Object Op -eq $op | ForEach-Object Took)
  Check "$op took $($took -join ', ') s" ($took.Count -ge 1 -and $took[0] -ge $least -and $took[0] -lt $least + 1)
}
Close-App $app
Test-Quiet (Read-Journal $draft)

foreach ($how in 'shutdown', 'window') {
  Write-Host "`n======== 3b: closed by $how in the middle of a search of 24 s"
  $draft = "$env:RUNNER_TEMP\draft-search-$how"
  $source = (New-Item -ItemType Directory -Force "$draft\source").FullName
  $app = Open-App $exe $draft @{ PROOF_SOURCE = $source } '--run'
  Start-Sleep 15
  $search = Send-Later $draft 'search' '{"text":"two"}'
  Start-Sleep 5
  Check 'the search still waits' (-not $search.HasExited)
  $clock = [Diagnostics.Stopwatch]::StartNew()
  Close-App $app $how
  $held = $clock.Elapsed.TotalSeconds
  Check "the close waited $([math]::Round($held, 1)) s for the search" ($held -gt 12 -and $held -lt 30)
  Show-Asked @(Get-Asked $source)
  Test-Quiet (Read-Journal $draft)
}
Remove-TestHook
Finish 'ITEM 3'
exit 0
