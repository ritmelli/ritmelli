# Item 3, on the exe that the Build of the PR made from the head: the app suspended for 20 s and then for 90 s, in each of two runs of it.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build
foreach ($run in 1, 2) {
  Write-Host "`n======== item 3, run $run of the app"
  $draft = "$env:RUNNER_TEMP\draft-suspended-$run"
  $app = Open-App $exe $draft
  Start-Sleep 15
  foreach ($seconds in 20, 90) { Suspend-App $app $seconds; Start-Sleep 15 }
  Check 'the watch still runs' (@(Read-Threads $app | ForEach-Object Name) -contains 'stall-watch')
  Close-App $app
  $told = Read-Journal $draft
  Test-Quiet $told
  $said = Get-Whole $told
  Check "one app.suspended for each, and nothing else of the whole app: $(Format-Whole $told)" ((@($said.code) -join ' ') -eq 'app.suspended app.suspended')
  if (@($said).Count -eq 2) {
    $first, $second = $said
    Check 'neither opens a report' ($first.opens -eq $false -and $second.opens -eq $false)
    Check 'each has the seconds of its suspension, with at most the wait of the watch more' ($first.numbers.lasted_seconds -ge 19.9 -and $first.numbers.lasted_seconds -le 22 -and $second.numbers.lasted_seconds -ge 89.9 -and $second.numbers.lasted_seconds -le 92)
  }
}
Remove-TestHook
Finish 'ITEM 3'
exit 0
