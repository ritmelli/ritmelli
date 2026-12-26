# Item 5, and the cases of item 7 in the app itself, on the installed app of the head with the plants of plant.py.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build

# What the app wrote at each step, by its name. `up` is on the clock of the journal.
function Read-Steps([string]$Draft) {
  $at = @{}
  foreach ($s in @(Get-Content -LiteralPath "$Draft\told.jsonl" -Encoding UTF8 | ForEach-Object { $_ | ConvertFrom-Json })) {
    $at[$s.event] = $s
    Write-Host "  up $([math]::Round($s.up, 3)) s  $($s.event), frame $($s.frame): $($s.threads -join ', ')"
  }
  $at
}

function Test-Stopped($At) {
  $took = $At['watch stopped'].up - $At['keeper stopped'].up
  Check 'the watch ran until its stop' ($At['keeper stopped'].threads -contains 'stall-watch')
  Check "the watch stopped in $([math]::Round($took * 1000, 1)) ms" ($took -le 1)
  Check 'the thread of the watch ended' ($At['watch stopped'].threads -notcontains 'stall-watch' -and $At['closed'].threads -notcontains 'stall-watch')
}

foreach ($each in @(@('window', @{}), @('shutdown', @{}), @('shutdown', @{ PROOF_NO_WATCH = '1' }))) {
  $how, $more = $each
  Write-Host "`n======== item 5: closed by $how during a search of 15 s $(if ($more.Count) { '(the same with no watch, to compare the threads)' })"
  $draft = "$env:RUNNER_TEMP\draft-close-$([guid]::NewGuid().ToString('N').Substring(0, 6))"
  $null = New-Item -ItemType Directory -Force $draft
  $app = Open-App $exe $draft (@{ PROOF_SEARCH = '1'; PROOF_OUT = "$draft\told.jsonl" } + $more)
  Start-Sleep 30
  $body = "$draft\search.json"
  [IO.File]::WriteAllText($body, '{"text":"one"}')
  $search = Start-Process curl.exe -ArgumentList '-s', '-m', '40', '-o', "`"$draft\answer.txt`"", '-X', 'POST', '-H', '"Content-Type: application/json"', '-d', "`"@$body`"", "$pc/api/command/search" -PassThru -WindowStyle Hidden
  Start-Sleep 2
  Check 'the search still waits' (-not $search.HasExited)
  Close-App $app $how
  if (-not $search.HasExited) { $null = $search.WaitForExit(5000) }
  $at = Read-Steps $draft
  $waited = $at['keeper stopped'].up - $at['close begins'].up
  Check "the close waited for the search: $([math]::Round($waited, 2)) s" ($waited -gt 8)
  if (-not $more.Count) { Test-Stopped $at }
  $new = @($at['main ends'].threads | Where-Object { $at['before served'].threads -notcontains $_ })
  Write-Host "  threads as the app ends that were not there before it served: $($new.Count): $(($new | Sort-Object) -join ', ')"
  Test-Quiet (Read-Journal $draft)
}

foreach ($how in 'still', 'last', 'closed') {
  $what = @{ still = 'the sound already still when the watch starts'; last = 'a stall that ends between the last turn and the stop'; closed = 'a stall still held at the close' }[$how]
  Write-Host "`n======== item 7 in the app: $what"
  $draft = "$env:RUNNER_TEMP\draft-$how"
  $null = New-Item -ItemType Directory -Force $draft
  $app = Open-App $exe $draft @{ PROOF_HOLD = $how; PROOF_OUT = "$draft\told.jsonl" }
  Start-Sleep 32
  Close-App $app
  $at = Read-Steps $draft
  Test-Stopped $at
  $told = Read-Journal $draft
  $stalls = Get-Stalls $told
  $kinds = @($stalls.kind) -join ' '
  Check "the lines of a stall: $kinds" ($kinds -eq $(if ($how -eq 'closed') { 'stall' } else { 'stall health' }))
  $stall, $over = $stalls
  $stuck = @($stall.threads | Where-Object stuck)
  Check "one thread is stuck, $($stuck.name -join ' ')" ($stuck.Count -eq 1 -and $stuck[0].name -eq 'ritmelli-sound')
  if ($how -eq 'still') {
    $after = $stall.up - $at['stall watch starts'].up
    Check "the sound had given frames, and was held before the watch started: frame $($at['sound held'].frame), then $($at['stall watch starts'].frame)" ($at['sound held'].frame -gt 0 -and $at['sound held'].frame -eq $at['stall watch starts'].frame)
    Check "told $([math]::Round($after, 2)) s after the watch started" ($after -ge 2.9 -and $after -lt 4)
    Check "the end: opens $($over.opens), over $($over.numbers.over), lasted $($over.numbers.lasted_seconds) s" ($over.opens -eq $false -and $over.numbers.over -eq $true -and $over.numbers.lasted_seconds -ge 7.9 -and $over.numbers.lasted_seconds -lt 10)
  }
  if ($how -eq 'last') {
    Check 'no turn between the end of the stall and the stop' ($null -ne $at['looks since: 0'])
    Check "the end was told by the last look: up $($over.up), after the stop began at $([math]::Round($at['keeper stopped'].up, 3))" ($over.up -ge $at['keeper stopped'].up - 0.02 -and $over.opens -eq $false -and $over.numbers.over -eq $true)
  }
  if ($how -eq 'closed') { Check 'the sound was still held as the watch stopped' ($at['stall watch starts'].frame -lt $at['sound held'].frame -and $at['sound held'].frame -eq $at['watch stopped'].frame) }
  Test-Whole $told
}
Remove-TestHook
Finish 'ITEM 5, AND ITEM 7 IN THE APP'
exit 0
