# Item 3, the second half, on the planted app: closed during a search of 15 s, by its window and by shutdown, and then
# once more with the close itself held for 15 s, after the loop of the connection ended.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build
foreach ($each in @(@('window', @{}), @('shutdown', @{}), @('shutdown', @{ PROOF_CLOSE = '1' }))) {
  $how, $more = $each
  Write-Host "`n======== item 3: closed by $how, during a search of 15 s$(if ($more.Count) { ', with the close held for 15 s' })"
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
  if ($more.Count) { Check "the close was slow: $([math]::Round($waited, 2)) s" ($waited -ge 15) }
  else { Check "the close did not wait for the search: $([math]::Round($waited, 2)) s" ($waited -lt 2) }
  $took = $at['watch stopped'].at - $at['keeper stopped'].at
  Check "the watch ran until its stop: $($at['keeper stopped'].threads -contains 'stall-watch')" ($at['keeper stopped'].threads -contains 'stall-watch')
  Check "the watch stopped in $([math]::Round($took * 1000, 2)) ms" ($took -le 1)
  Check 'no thread of the watch is left' ($at['watch stopped'].threads -notcontains 'stall-watch' -and $at['main ends'].threads -notcontains 'stall-watch')
  Test-Quiet (Read-Journal $draft)
}
Remove-TestHook
Finish 'ITEM 3, CLOSED'
exit 0
