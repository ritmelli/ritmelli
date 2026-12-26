# Items 1 and 4 of the card, with the installed app: a setup with no filter DLL, then a state that names a log with ..\
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][string]$NoDll)
. "$PSScriptRoot\common.ps1"
Test-Tree
$info, $null = Get-Build $Build
Say "the build says version $($info.version), channel $($info.channel); the setup is $(Split-Path $NoDll -Leaf)"
Set-TestHook
$log = "$env:RUNNER_TEMP\no-dll.log"
Install $NoDll 9 $log
Check 'item 1: the setup exited with 9' $true
$null = Disable-ScheduledTask -TaskName $Tasks[0].TrimStart('\')
$ours = @(Get-Content -LiteralPath $log | Where-Object { $_ -match 'mic filter: |protected folder: |not downloaded: ' })
$ours | ForEach-Object { Write-Host "  setup log: $_" }
Check 'item 1: the 9 comes from the missing DLL: mic filter: failed: FileNotFoundError' ([bool]($ours -match 'mic filter: failed: FileNotFoundError'))
Check 'item 1: the setup found the app folder protected' (($ours -match '   protected folder: ') -and -not ($ours -match 'unprotected folder: '))
Say "the owner of the app folder: $((Get-Acl -LiteralPath $app).Owner); the filter DLL is in the app: $(Test-Path -LiteralPath "$app\_internal\microfone\micfx.dll")"
$result = Get-Content -LiteralPath "$app\microfone\result.json" -Raw
Write-Host "  result.json: $result"
$left = $result | ConvertFrom-Json

Set-Draft 'one'
$null = Invoke-Opening 'item 1, the first opening'
$faults = Get-Faults 'mic_setup'
$failed = Get-Reasons 'mic_setup.*'
Show 'told' $faults
Show 'told' $failed
Check "item 1: one fault of the process mic_setup, of the type $($faults[0].fault.type), that opens a report: $($faults[0].opens)" ($faults.Count -eq 1 -and $faults[0].fault.type -eq 'FileNotFoundError' -and $faults[0].opens)
Check 'item 1: its lines of code are those the mic setup left' ($faults[0].fault.frames.Count -gt 0 -and ($faults[0].fault | ConvertTo-Json -Compress -Depth 12) -ceq ($left.fault.fault | ConvertTo-Json -Compress -Depth 12))
Check "item 1: one mic_setup.failed, with by_task $($failed[0].numbers.by_task) and microphones $($failed[0].numbers.microphones)" ($failed.Count -eq 1 -and $failed[0].code -eq 'mic_setup.failed' -and $failed[0].numbers.by_task -is [bool] -and -not $failed[0].numbers.by_task -and $failed[0].numbers.microphones -eq 0)
$null = Invoke-Opening 'item 1, the second opening'
Check 'item 1: the second opening added none' ((Get-Faults 'mic_setup').Count -eq 1 -and (Get-Reasons 'mic_setup.*').Count -eq 1)
Check 'item 1: with no log named, no line of a setup log is told' ((Get-Reasons 'setup.*').Count -eq 0)
Test-Private 'item 1' @('micfx', 'No such file')

# item 4: the same log, in the app folder, which ..\ reaches from atualizacao\, and then where the update task puts it
$name = 'instalador-0.900.2.log'
$folder = (New-Item -ItemType Directory -Force "$app\atualizacao").FullName
Copy-Item -LiteralPath $log "$app\$name"
Set-Audit "$app\$name"
$named = { param($n) [IO.File]::WriteAllText("$folder\estado.json", (@{ estado = 'parado'; log = $n } | ConvertTo-Json -Compress)); Write-Host "  estado.json: $([IO.File]::ReadAllText("$folder\estado.json"))" }
& $named "..\$name"
Set-Draft 'four'
Check "item 4: from atualizacao\, ..\$name is a log there to read" (Test-Path -LiteralPath "$folder\..\$name")
$since = Get-Date
$id = Invoke-Opening 'item 4, the name with ..\'
$reads = Get-Reads $id $since "*\$name"
Check "item 4: nothing of it is told, and Windows logged $($reads.Count) reads of it by the app" ((Get-Reasons 'setup.*').Count -eq 0 -and $reads.Count -eq 0)
Check 'item 4: the reader of the log keeps no bookmark' ([bool](Select-String -LiteralPath $marks -Pattern '^\{"setup_log": null\}$' -Quiet))
Copy-Item -LiteralPath $log "$folder\$name"
Set-Audit "$folder\$name"
& $named $name
$since = Get-Date
$id = Invoke-Opening 'item 4, the control: the same log by its plain name'
$reads = Get-Reads $id $since "*\$name"
$told = Get-Reasons 'setup.*'
Show 'told' $told
Check "item 4, the control: it is told once, exit $($told[0].numbers.exit), and Windows logged $($reads.Count) reads of it by the app" ($told.Count -eq 1 -and $told[0].code -eq 'setup.mic_filter_failed' -and $told[0].numbers.exit -eq 9 -and $reads.Count -gt 0)
Test-Private 'item 4' @('micfx', 'instalador')
Complete-Proof 'ITEMS 1 AND 4'
