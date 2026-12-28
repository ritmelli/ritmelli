# Item 3: the mic task, which runs --microfone instala-todos, is killed halfway, and the app opens 5 minutes later.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\common.ps1"
Test-Tree
$info, $setup = Get-Build $Build
Set-TestHook
Install $setup 0 "$env:RUNNER_TEMP\setup.log"
$null = Disable-ScheduledTask -TaskName $Tasks[0].TrimStart('\')
$result = "$app\microfone\result.json"
# the mic setup swaps the file while this script looks at it: the share lets it
function Read-Result {
  try {
    $file = [IO.File]::Open($result, 'Open', 'Read', 'ReadWrite, Delete')
    try { (New-Object IO.StreamReader $file).ReadToEnd() } finally { $file.Close() }
  } catch { '' }
}
Set-Draft 'three'
$null = Invoke-Opening 'before: a mic setup that went well'
Check 'a mic setup that went well tells nothing' ((Get-Reasons 'mic_setup.*').Count -eq 0 -and (Get-Faults 'mic_setup').Count -eq 0)

# another DLL in the folder: the mic setup has to stop the audio service and put its own there, which takes seconds
Add-Content -LiteralPath "$app\microfone\micfx.dll" 'x'
$task = Get-ScheduledTask -TaskPath '\Ritmelli\' -TaskName $Tasks[1].Split('\')[-1]
Say "the task runs $($task.Actions[0].Execute) $($task.Actions[0].Arguments) as $($task.Principal.UserId)"
Start-ScheduledTask -InputObject $task
$clock, $text = [Diagnostics.Stopwatch]::StartNew(), ''
while ($clock.Elapsed.TotalSeconds -lt 60 -and $text -notmatch '"ended": false') { Start-Sleep -Milliseconds 30; $text = Read-Result }
$running = @(Get-Process -Name ritmelli -ErrorAction SilentlyContinue)
foreach ($each in $running) { Stop-Process -Id $each.Id -Force }
Check "one mic setup ran, and it had not ended when it was killed, $([math]::Round($clock.Elapsed.TotalSeconds, 2)) s after the task was asked to run" ($running.Count -eq 1 -and $text -match '"ended": false')
$null = Wait-Until 30 { -not (Get-Process -Name ritmelli -ErrorAction SilentlyContinue) }
Start-Sleep 3
$text = Read-Result
Write-Host "  result.json: $text"
$left = $text | ConvertFrom-Json
Check "result.json stays with ended $($left.ended), by_task $($left.by_task)" ($left.ended -is [bool] -and -not $left.ended -and $left.by_task)
$began = [DateTimeOffset]::Parse(([regex]::Match($text, '"at": "([^"]+)"').Groups[1].Value), [Globalization.CultureInfo]::InvariantCulture)
$age = { [math]::Round(([DateTimeOffset]::UtcNow - $began).TotalSeconds) }

$null = Invoke-Opening "too early, $(& $age) s after it began"
Check "nothing told yet, $(& $age) s after it began" ((Get-Reasons 'mic_setup.*').Count -eq 0)
Start-Sleep -Seconds ([math]::Max(0, 301 - (& $age)))
$null = Invoke-Opening "5 minutes later, $(& $age) s after it began"
$told = Get-Reasons 'mic_setup.*'
Show $told
Check "one $($told[0].code), with by_task $($told[0].numbers.by_task)" ($told.Count -eq 1 -and $told[0].code -eq 'mic_setup.did_not_end' -and $told[0].numbers.by_task -eq $true)
Check 'no fault of the mic setup or of its check' ((Get-Faults 'mic_setup').Count -eq 0 -and (Get-Faults 'mic_check').Count -eq 0)
$null = Invoke-Opening 'once more'
Check 'another opening added none' ((Get-Reasons 'mic_setup.*').Count -eq 1)
Test-Private 'item 3'
Complete-Proof 'ITEM 3'
