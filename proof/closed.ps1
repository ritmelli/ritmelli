# Item 5, on the installed app of the head with the plants of plant.py: closed during a search of 15 s, by its window and by shutdown, and
# then with no watch, to compare the threads that are left.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build
$left = [ordered]@{}
foreach ($each in @(@('window', @{}), @('shutdown', @{}), @('shutdown', @{ PROOF_NO_WATCH = '1' }))) {
  $how, $more = $each
  $run = "$how$(if ($more.Count) { ', with no watch' })"
  Write-Host "`n======== item 5: closed by $run, during a search of 15 s"
  $draft = "$env:RUNNER_TEMP\draft-close-$([guid]::NewGuid().ToString('N').Substring(0, 6))"
  $null = New-Item -ItemType Directory -Force $draft
  $app = Open-App $exe $draft (@{ PROOF_SEARCH = '1'; PROOF_OUT = "$draft\told.jsonl" } + $more)
  Start-Sleep 45
  $body = "$draft\search.json"
  [IO.File]::WriteAllText($body, '{"text":"one"}')
  $search = Start-Process curl.exe -ArgumentList '-s', '-m', '40', '-o', "`"$draft\answer.txt`"", '-X', 'POST', '-H', '"Content-Type: application/json"', '-d', "`"@$body`"", "$pc/api/command/search" -PassThru -WindowStyle Hidden
  Start-Sleep 2
  Check 'the search still waits' (-not $search.HasExited)
  Close-App $app $how
  if (-not $search.HasExited) { $null = $search.WaitForExit(5000) }
  $steps = @(Get-Content -LiteralPath "$draft\told.jsonl" -Encoding UTF8 | ForEach-Object { $_ | ConvertFrom-Json })
  $at = @{}
  foreach ($s in $steps) { $at[$s.event] = $s; Write-Host "  $([math]::Round($s.at - $steps[0].at, 4)) s  $($s.event): $($s.threads -join ', ')" }
  $waited = $at['keeper stopped'].at - $at['close begins'].at
  Check "the close waited for the search: $([math]::Round($waited, 2)) s" ($waited -gt 8)
  $took = $at['watch stopped'].at - $at['keeper stopped'].at
  Check "the watch ran until its stop: $($at['keeper stopped'].threads -contains 'stall-watch')" (($at['keeper stopped'].threads -contains 'stall-watch') -eq (-not $more.Count))
  Check "the watch stopped in $([math]::Round($took * 1000, 2)) ms" ($took -le 1)
  Check 'no thread of the watch is left' ($at['watch stopped'].threads -notcontains 'stall-watch' -and $at['main ends'].threads -notcontains 'stall-watch')
  $new = @($at['main ends'].threads | Where-Object { $at['before served'].threads -notcontains $_ })
  Write-Host "  threads as the app ends that were not there before it served: $($new -join ', ')"
  # the number in the name of a thread is only the order it began in
  $left[$run] = (@($new | ForEach-Object { $_ -replace '^(Thread|Dummy)-\d+', '$1' } | Sort-Object) -join ', ')
  $told = Read-Journal $draft
  Say "lines of the whole app: $(Format-Whole $told)"
  Test-Quiet $told
}
Write-Host "`n======== the threads left, by run"
$left.GetEnumerator() | ForEach-Object { Write-Host "  $($_.Key): $($_.Value)" }
Check 'the app leaves the same threads with the watch and without it, so the watch leaves none' (@($left.Values | Select-Object -Unique).Count -eq 1)
Remove-TestHook
Finish 'ITEM 5'
exit 0
