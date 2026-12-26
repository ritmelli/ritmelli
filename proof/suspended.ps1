# Item 3, on the exe that the Build of the PR made from the head.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build
$draft = "$env:RUNNER_TEMP\draft-suspended"
$app = Open-App $exe $draft
Start-Sleep 20
Show-Threads $app
foreach ($seconds in 20, 90, 20, 90) { Suspend-App $app $seconds; Start-Sleep 20 }
Show-Threads $app
Close-App $app
Test-Quiet (Read-Journal $draft)
Remove-TestHook
Finish 'ITEM 3'
exit 0
