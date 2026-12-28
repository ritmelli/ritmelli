# Items 1 and 4, with the installed app: a setup with no filter DLL, then a state that names a log with ..\
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][string]$NoDll)
. "$PSScriptRoot\common.ps1"
Test-Tree
$null = Get-Build $Build
Set-TestHook
$log = "$env:RUNNER_TEMP\no-dll.log"
Install $NoDll 9 $log
Check 'item 1: the setup exited with 9' $true
$null = Disable-ScheduledTask -TaskName $Tasks[0].TrimStart('\')
$ours = @(Get-Content -LiteralPath $log | Where-Object { $_ -match 'mic filter: |protected folder: |not downloaded: ' })
$ours | ForEach-Object { Write-Host "  setup log: $_" }
Check 'item 1: the 9 comes from the missing DLL: mic filter: failed: FileNotFoundError' ([bool]($ours -match 'mic filter: failed: FileNotFoundError'))
Check "item 1: the setup found the app folder protected; its owner is $((Get-Acl -LiteralPath $app).Owner)" (($ours -match '   protected folder: ') -and -not ($ours -match 'unprotected folder: '))
$result = Get-Content -LiteralPath "$app\microfone\result.json" -Raw
Write-Host "  result.json: $result"
$left = $result | ConvertFrom-Json

Set-Draft 'one'
$null = Invoke-Opening 'item 1, the first opening'
$faults, $failed = (Get-Faults 'mic_setup'), (Get-Reasons 'mic_setup.*')
Show ($faults + $failed)
Check "item 1: one fault of the process mic_setup, of the type $($faults[0].fault.type), that opens a report: $($faults[0].opens)" ($faults.Count -eq 1 -and $faults[0].fault.type -eq 'FileNotFoundError' -and $faults[0].opens)
Check 'item 1: its lines of code are those the mic setup left' ($faults[0].fault.frames.Count -gt 0 -and ($faults[0].fault | ConvertTo-Json -Compress -Depth 12) -ceq ($left.fault.fault | ConvertTo-Json -Compress -Depth 12))
Check "item 1: one mic_setup.failed, with by_task $($failed[0].numbers.by_task) and microphones $($failed[0].numbers.microphones)" ($failed.Count -eq 1 -and $failed[0].code -eq 'mic_setup.failed' -and $failed[0].numbers.by_task -is [bool] -and -not $failed[0].numbers.by_task -and $failed[0].numbers.microphones -eq 0)
$null = Invoke-Opening 'item 1, the second opening'
Check 'item 1: the second opening added none' ((Get-Faults 'mic_setup').Count -eq 1 -and (Get-Reasons 'mic_setup.*').Count -eq 1)
Check 'item 1: with no log named, no line of a setup log is told' ((Get-Reasons 'setup.*').Count -eq 0)
Test-Private 'item 1' @('micfx', 'No such file')

# From now on, whoever opens the file to read it is in the security log of Windows.
function Set-Audit([string]$File) {
  $null = Invoke-Tool auditpol.exe @('/set', '/subcategory:{0CCE921D-69AE-11D9-BED3-505054503030}', '/success:enable')
  $acl = [IO.File]::GetAccessControl($File, [Security.AccessControl.AccessControlSections]::Audit)
  $everyone = New-Object Security.Principal.SecurityIdentifier 'S-1-1-0'
  $acl.AddAuditRule((New-Object Security.AccessControl.FileSystemAuditRule $everyone, 'ReadData', 'Success'))
  [IO.File]::SetAccessControl($File, $acl)
}
function Get-Reads([int]$Id, [datetime]$Since) {
  , @(Get-WinEvent -FilterHashtable @{ LogName = 'Security'; Id = 4663; StartTime = $Since } -ErrorAction SilentlyContinue |
    Where-Object { $_.Properties[6].Value -like "*\$name" -and [int64]$_.Properties[10].Value -eq $Id })
}
function Set-State([string]$Named) {
  [IO.File]::WriteAllText("$folder\estado.json", (@{ estado = 'parado'; log = $Named } | ConvertTo-Json -Compress))
  Write-Host "  estado.json: $([IO.File]::ReadAllText("$folder\estado.json"))"
}
# the same log, in the app folder, which ..\ reaches from atualizacao\, and then where the update task puts it
$name = 'instalador-0.900.2.log'
$folder = (New-Item -ItemType Directory -Force "$app\atualizacao").FullName
Copy-Item -LiteralPath $log "$app\$name"
Set-Audit "$app\$name"
Set-State "..\$name"
Set-Draft 'four'
Check "item 4: from atualizacao\, ..\$name is a log there to read" (Test-Path -LiteralPath "$folder\..\$name")
$since = Get-Date
$reads = Get-Reads (Invoke-Opening 'item 4, the name with ..\') $since
Check "item 4: nothing of it is told, and Windows logged $($reads.Count) reads of it by the app" ((Get-Reasons 'setup.*').Count -eq 0 -and $reads.Count -eq 0)
Check 'item 4: the reader of the log keeps no bookmark' ([bool](Select-String -LiteralPath $marks -Pattern '^\{"setup_log": null\}$' -Quiet))
Copy-Item -LiteralPath $log "$folder\$name"
Set-Audit "$folder\$name"
Set-State $name
$since = Get-Date
$reads = Get-Reads (Invoke-Opening 'item 4, the control: the same log by its plain name') $since
$told = Get-Reasons 'setup.*'
Show $told
Check "item 4, the control: it is told once, exit $($told[0].numbers.exit), and Windows logged $($reads.Count) reads of it by the app" ($told.Count -eq 1 -and $told[0].code -eq 'setup.mic_filter_failed' -and $told[0].numbers.exit -eq 9 -and $reads.Count -gt 0)
Test-Private 'item 4' @('micfx', 'instalador')
Complete-Proof 'ITEMS 1 AND 4'
