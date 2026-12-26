# Item 2, on the installed app of the head with the plants: an effect that hangs, the same as the app closes, and a reaction that hangs.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build
$opening = 'ports/sound_device/run.py', 'open_devices', (Get-Line 'ports\sound_device\run.py' '^        time\.sleep\(40\)$')
$reacting = 'features/devices/on_devices_failed.py', 'devices_failed', (Get-Line 'features\devices\on_devices_failed.py' '^        time\.sleep\(10\)$')
# a microphone that no PC has: the call always ends in the reaction to DevicesFailed
$choice = '{"mic":"No such microphone"}'

# One stall told, by its name and with the planted line in the stuck thread, and then its second line. Gives both.
function Test-Planted($Told, [string]$Code, [string]$Job, [int]$After, [int]$Slept, $Plant) {
  $stalls = Get-Stalls $Told
  Check "two lines of a stall, the stall and then its end: $(@($stalls.kind) -join ' ')" ((@($stalls.kind) -join ' ') -eq 'stall health')
  $stall, $over = $stalls
  $seconds, $lasted = $stall.numbers.seconds, $over.numbers.lasted_seconds
  Check "the stall: $($stall.code), job $($stall.job), opens $($stall.opens), after $seconds s" ($stall.code -ceq $Code -and $stall.job -ceq $Job -and $stall.opens -eq $false -and $seconds -ge $After -and $seconds -lt $After + 2)
  $stuck = @($stall.threads | Where-Object stuck)
  $last = @($stuck[0].frames)[-1]
  Check "one thread is stuck, at $($last.file):$($last.line) $($last.function), and the plant is $($Plant[0]):$($Plant[2]) $($Plant[1])" ($stuck.Count -eq 1 -and $last.file -ceq $Plant[0] -and $last.function -ceq $Plant[1] -and $last.line -eq $Plant[2])
  Check "the end: $($over.code), opens $($over.opens), over $($over.numbers.over), lasted $lasted s of the $Slept s of the plant" ($over.code -ceq $Code -and $over.opens -eq $false -and $over.numbers.over -eq $true -and [math]::Abs($lasted - $Slept) -le 1.5)
  Check 'no fault of the watch' (@($Told | Where-Object where -eq 'stall-watch').Count -eq 0)
  Test-Whole $Told
}

Write-Host "`n======== 2a: time.sleep(40), once, in open_devices"
$draft = "$env:RUNNER_TEMP\draft-open"
$app = Open-App $exe $draft @{ PROOF_OPEN = '1' }
Start-Sleep 10
$null = Send-Later $draft 'choose_devices' $choice
Start-Sleep 50
Check 'the app answers' (Test-Answers)
Close-App $app
Test-Planted (Read-Journal $draft) 'stall.devices' 'OpenDevices' 30 40 $opening

Write-Host "`n======== 2b: the same plant, and the app told to close while open_devices sleeps"
$draft = "$env:RUNNER_TEMP\draft-close"
$app = Open-App $exe $draft @{ PROOF_OPEN = '1' }
Start-Sleep 10
$began = (Get-Date) - $app.StartTime
$null = Send-Later $draft 'choose_devices' $choice
Start-Sleep 3
$asked = (Get-Date) - $app.StartTime
$clock = [Diagnostics.Stopwatch]::StartNew()
Close-App $app
$held = $clock.Elapsed.TotalSeconds
$told = Read-Journal $draft
Test-Planted $told 'stall.devices' 'OpenDevices' 30 40 $opening
Say "choose_devices $([math]::Round($began.TotalSeconds, 1)) s and the close $([math]::Round($asked.TotalSeconds, 1)) s after the process began"
Check "the close waited $([math]::Round($held, 1)) s for the plant" ($held -gt 30 -and $held -lt 45)
$stall, $over = Get-Stalls $told
Check "the stall is told $([math]::Round($stall.up, 1)) s after the start, past the close asked" ($stall.up -gt $asked.TotalSeconds)
$at = [array]::IndexOf(@($told | ForEach-Object { "$($_.kind) $($_.code)" }), 'health stall.devices')
Check "the end line comes after the second line of the stall: $(@($told | Select-Object -Skip $at | ForEach-Object kind) -join ' ')" ($at -gt 0 -and @($told)[-1].kind -eq 'end')

Write-Host "`n======== 2c: time.sleep(10), once, in the reaction to DevicesFailed"
$draft = "$env:RUNNER_TEMP\draft-reaction"
$app = Open-App $exe $draft @{ PROOF_REACTION = '1' }
Start-Sleep 10
$null = Send-Later $draft 'choose_devices' $choice
Start-Sleep 20
Check 'the app answers' (Test-Answers)
Close-App $app
Test-Planted (Read-Journal $draft) 'stall.box' 'DevicesFailed' 5 10 $reacting

Remove-TestHook
Finish 'ITEM 2'
exit 0
