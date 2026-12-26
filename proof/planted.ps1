# Item 2, on the installed app with the plants: an effect that hangs, the same as the app closes, and a reaction that hangs.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build
$opening = @{ Plant = 'PROOF_OPEN'; Code = 'stall.devices'; Job = 'OpenDevices'; After = 30; Slept = 40; File = 'ports/sound_device/run.py'; In = 'open_devices' }
$reacting = @{ Plant = 'PROOF_REACTION'; Code = 'stall.box'; Job = 'DevicesFailed'; After = 5; Slept = 10; File = 'features/devices/on_devices_failed.py'; In = 'devices_failed' }

foreach ($case in @(@('open', $opening, 50), @('closed', $opening, 3), @('reaction', $reacting, 20))) {
  $name, $want, $wait = $case
  Write-Host "`n======== ${name}: time.sleep($($want.Slept)), once, in $($want.In), and the app told to close $wait s after the call"
  $line = (Select-String "$PSScriptRoot\..\src\ritmelli\$($want.File)" -Pattern "^        time\.sleep\($($want.Slept)\)$").LineNumber
  $draft = "$env:RUNNER_TEMP\draft-$name"
  $app = Open-App $exe $draft @{ ($want.Plant) = '1' }
  Start-Sleep 10
  # a microphone that no PC has: the call always ends in the reaction to DevicesFailed
  $null = Send-Later $draft 'choose_devices' '{"mic":"No such microphone"}'
  Start-Sleep $wait
  $asked = ((Get-Date) - $app.StartTime).TotalSeconds
  $took = Close-App $app
  $stalls = @(Read-Stalls $draft)
  Check "two lines, the stall and its end: $($stalls.kind)" ("$($stalls.kind)" -eq 'stall health')
  $stall, $over = $stalls
  $seconds, $lasted = $stall.numbers.seconds, $over.numbers.lasted_seconds
  Check "the stall: $($stall.code), job $($stall.job), opens $($stall.opens), after $seconds s" ($stall.code -ceq $want.Code -and $stall.job -ceq $want.Job -and $stall.opens -eq $false -and $seconds -ge $want.After -and $seconds -lt $want.After + 2)
  $stuck = @($stall.threads | Where-Object stuck)
  $at = @($stuck[0].frames)[-1]
  Check "$($stuck.Count) thread is stuck, at $($at.file):$($at.line) $($at.function), and the plant is at line $line" ($stuck.Count -eq 1 -and $at.file -ceq $want.File -and $at.function -ceq $want.In -and $at.line -eq $line)
  Check "the end: $($over.code), opens $($over.opens), over $($over.numbers.over), lasted $lasted s" ($over.code -ceq $want.Code -and $over.opens -eq $false -and $over.numbers.over -eq $true -and [math]::Abs($lasted - $want.Slept) -le 1.5)
  if ($name -eq 'closed') {
    Check "the close waited $took s for the plant, and the stall was told $([math]::Round($stall.up - $asked, 1)) s after it was asked" ($took -gt 30 -and $took -lt 45 -and $stall.up -gt $asked)
  } else { Check "the close waited $took s" ($took -lt 10) }
}
Finish 'ITEM 2'
