# Item 2, on the installed app of the head with the plants of plant.py: a sum in C holds the interpreter for 5 s, in 12 runs of the app, and for 90 s in one more.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build
$source = "$PSScriptRoot\..\src\ritmelli\transports\run.py"
$line = @(Select-String -LiteralPath $source -Pattern '^    sum\(repeat\(0, count\)\)\r?$')
if ($line.Count -ne 1) { throw 'the plant is not one line of run.py' }
$line = $line[0].LineNumber
$rows = @()

foreach ($try in 1..13) {
  $seconds = if ($try -le 12) { 5 } else { 90 }
  Write-Host "`n======== item 2, try ${try}: $seconds s"
  $draft = "$env:RUNNER_TEMP\draft-held-$try"
  $null = New-Item -ItemType Directory -Force $draft
  $arm = "$draft\arm"
  $app = Open-App $exe $draft @{ PROOF_HOLD = $arm; PROOF_HOLD_S = "$seconds" }
  Start-Sleep -Milliseconds (4000 + 83 * $try)
  Check 'before the plant, the app answers' (Test-Answers)
  $null = New-Item -ItemType File $arm
  $ran = Wait-Until ($seconds * 2 + 30) { if (Test-Path -LiteralPath "$arm.ran") { Start-Sleep -Milliseconds 300; Get-Content -LiteralPath "$arm.ran" -Raw | ConvertFrom-Json } }
  if (-not $ran) { throw 'the plant did not end' }
  Start-Sleep 4
  Check 'after the plant, the app answers' (Test-Answers)
  Close-App $app
  $told = Read-Journal $draft
  $whole = @(Get-Whole $told)
  $only = ($whole.Count -eq 1) -and ($whole[0].code -eq 'stall.interpreter') -and (@(Get-Stalls $told).Count -eq 1)
  Check "the plant held for $([math]::Round($ran.held, 2)) s, with $([math]::Round($ran.worked, 2)) s of processor" ($ran.held -ge $seconds * 0.9 -and $ran.held -le $seconds * 1.5)
  Check "one stall.interpreter, no other stall, no app.slept and no app.suspended: $(Format-Whole $told)" $only
  $stall = @($told | Where-Object code -eq 'stall.interpreter')[0]
  $threads = @($stall.threads)
  $at = @($threads | ForEach-Object { $_.frames } | Where-Object { $_.file -eq 'transports/run.py' -and $_.function -eq 'planted_sum' })
  $where = if ($at) { "line $($at[0].line), $(if ($at[0].line -eq $line) { 'the sum' } else { "$($at[0].line - $line) after the sum" })" } else { 'not there' }
  Check "it opens a report, marks no thread, and has the seconds of the hold with at most the wait of the watch more: $($stall.numbers.seconds)" ($stall.opens -eq $true -and @($threads | Where-Object stuck).Count -eq 0 -and $stall.numbers.seconds -ge $ran.held - 0.1 -and $stall.numbers.seconds -le $ran.held + 1.5)
  Say "the planted function in the lines of the $($threads.Count) threads: $where"
  foreach ($t in @($threads | Where-Object name -eq 'the-plant')) { Write-Host "    $($t.name): $(@($t.frames | ForEach-Object { "$($_.file):$($_.line) $($_.function)" }) -join ' > ')" }
  Check 'no fault of the watch' (@($told | Where-Object where -eq 'stall-watch').Count -eq 0)
  Test-Whole $told
  $rows += [pscustomobject]@{ Try = $try; Held = [math]::Round($ran.held, 2); Told = Format-Whole $told; Only = $only; Function = $where; There = [bool]$at }
}

Write-Host "`n======== item 2, the 13 tries; the sum is line $line"
$rows | ForEach-Object { Write-Host "  try $($_.Try): held $($_.Held) s; $($_.Told); the planted function: $($_.Function)" }
$there = @($rows | Where-Object { $_.Try -le 12 -and $_.There }).Count
Check "all 13 leave stall.interpreter, and nothing else: $(@($rows | Where-Object Only).Count)" (@($rows | Where-Object Only).Count -eq 13)
Check "the planted function is in the lines of the threads in $there of the 12" ($there -ge 6)
Remove-TestHook
Finish 'ITEM 2'
exit 0
