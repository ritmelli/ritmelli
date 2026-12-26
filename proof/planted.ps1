# Item 2, and the control of item 3, on the installed app of the head with the plants of plant.py.
param([Parameter(Mandatory)][string]$Build)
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
Finish 'ITEM 2, AND THE CONTROL OF ITEM 3'
exit 0
