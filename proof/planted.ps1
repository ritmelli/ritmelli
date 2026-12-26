# Items 2 and 5, and the control of item 3, on the installed app of the head with the plants of plant.py.
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][int]$Item)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build
$line = @(Select-String -LiteralPath "$PSScriptRoot\..\src\ritmelli\audio\ring.py" -Pattern '^            time\.sleep\(10\)$')
if ($line.Count -ne 1) { throw 'the plant is not one line of ring.py' }
$line = $line[0].LineNumber

# One stall told, with the planted line in the stuck thread, and its second line. Gives the stall.
function Test-Planted($Told) {
  $stalls = Get-Stalls $Told
  Check "two lines of a stall, the stall and then its end: $(@($stalls.kind) -join ' ')" ((@($stalls.kind) -join ' ') -eq 'stall health')
  $stall, $over = $stalls
  Check "the stall: $($stall.code), opens $($stall.opens), after $($stall.numbers.seconds) s" ($stall.code -eq 'stall.sound' -and $stall.opens -eq $true -and $stall.numbers.seconds -ge 3 -and $stall.numbers.seconds -lt 5)
  $stuck = @($stall.threads | Where-Object stuck)
  $last = @($stuck[0].frames)[-1]
  Check "one thread is stuck, $($stuck[0].name), at $($last.file):$($last.line) $($last.function), and the plant is line $line" ($stuck.Count -eq 1 -and $stuck[0].name -eq 'ritmelli-sound' -and $last.file -eq 'audio/ring.py' -and $last.function -eq 'run' -and $last.line -eq $line)
  Check "the end: $($over.code), opens $($over.opens), over $($over.numbers.over), lasted $($over.numbers.lasted_seconds) s" ($over.code -eq 'stall.sound' -and $over.opens -eq $false -and $over.numbers.over -eq $true -and $over.numbers.lasted_seconds -ge 9 -and $over.numbers.lasted_seconds -le 12)
  Test-Whole $Told
}

if ($Item -eq 2) {
Write-Host "`n======== item 2: time.sleep(10), once, in Lap.run"
$draft = "$env:RUNNER_TEMP\draft-lap"
$app = Open-App $exe $draft @{ PROOF_LAP_AT = '60' }
Start-Sleep 90
Close-App $app
Test-Planted (Read-Journal $draft)

Write-Host "`n======== the control of item 3: suspended for 20 s and 90 s, and then the sound stops"
$draft = "$env:RUNNER_TEMP\draft-control"
$app = Open-App $exe $draft @{ PROOF_LAP_AT = '240' }
$clock = [Diagnostics.Stopwatch]::StartNew()
Start-Sleep 15
Suspend-App $app 20
Start-Sleep 20
Suspend-App $app 90
$resumed = $clock.Elapsed.TotalSeconds
Start-Sleep -Seconds ([math]::Max(0, 270 - $clock.Elapsed.TotalSeconds))
Close-App $app
$told = Read-Journal $draft
Test-Planted $told
Check "the stall came after both suspensions: at $((Get-Stalls $told)[0].up) s, and the last one ended about $([math]::Round($resumed)) s after the window was ready" ((Get-Stalls $told)[0].up -gt $resumed)

Remove-TestHook
Finish 'ITEM 2'
exit 0
}

foreach ($each in @(@('window', @{}), @('shutdown', @{}), @('shutdown', @{ PROOF_NO_WATCH = '1' }))) {
  $how, $more = $each
  Write-Host "`n======== item 5: closed by $how during a search of 15 s $(if ($more.Count) { '(the same with no watch, to compare the threads)' })"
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
  foreach ($s in $steps) { $at[$s.event] = $s; Write-Host "  $([math]::Round($s.at - $steps[0].at, 3)) s  $($s.event): $($s.threads -join ', ')" }
  $waited = $at['keeper stopped'].at - $at['close begins'].at
  Check "the close waited for the search: $([math]::Round($waited, 2)) s" ($waited -gt 8)
  $took = $at['watch stopped'].at - $at['keeper stopped'].at
  if (-not $more.Count) {
    Check 'the watch ran until its stop' ($at['keeper stopped'].threads -contains 'stall-watch')
    Check "the watch stopped in $([math]::Round($took * 1000, 1)) ms" ($took -le 1)
    Check 'no thread of the watch is left' ($at['watch stopped'].threads -notcontains 'stall-watch' -and $at['closed'].threads -notcontains 'stall-watch')
  }
  $new = @($at['main ends'].threads | Where-Object { $at['before served'].threads -notcontains $_ })
  Write-Host "  threads as the app ends that were not there before it served: $(if ($new) { $new -join ', ' } else { 'none' })"
  Check 'no thread is left' ($new.Count -eq 0)
  Test-Quiet (Read-Journal $draft)
}
Remove-TestHook
Finish 'ITEM 5'
exit 0
