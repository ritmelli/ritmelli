# Item 4, on the exe that the Build of the PR made from the head: 10 min alone, with 30 s of full processor in the middle.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build
$draft = "$env:RUNNER_TEMP\draft-alone"
$app = Open-App $exe $draft
$clock = [Diagnostics.Stopwatch]::StartNew()
$cores = [Environment]::ProcessorCount
Start-Sleep 285
Say "alone for $([math]::Round($clock.Elapsed.TotalSeconds)) s; now $cores processors busy"
$busy = @(1..$cores | ForEach-Object { Start-Process powershell -ArgumentList '-NoProfile', '-Command', 'while ($true) {}' -PassThru -WindowStyle Hidden })
$full = [Diagnostics.Stopwatch]::StartNew()
Start-Sleep 3
$load = @(Get-Counter '\Processor(_Total)\% Processor Time' -SampleInterval 1 -MaxSamples 25 | ForEach-Object { $_.CounterSamples[0].CookedValue })
Start-Sleep -Milliseconds ([math]::Max(0, 30000 - $full.ElapsedMilliseconds))
$busy | ForEach-Object { Stop-Process -Id $_.Id -Force }
$sorted = @($load | Sort-Object)
Say "busy for $([math]::Round($full.Elapsed.TotalSeconds, 1)) s; processor in use, $($load.Count) samples of 1 s: least $([math]::Round($sorted[0], 1))%, median $([math]::Round($sorted[[int]($sorted.Count / 2)], 1))%"
Check 'the processor was full' ($sorted[[int]($sorted.Count / 2)] -ge 97)
Start-Sleep -Seconds ([math]::Max(0, 600 - $clock.Elapsed.TotalSeconds))
Say "alone for $([math]::Round($clock.Elapsed.TotalSeconds)) s"
Check 'the app answers' (Test-Answers)
Check 'the watch still runs' (@(Read-Threads $app | ForEach-Object Name) -contains 'stall-watch')
Close-App $app
$told = Read-Journal $draft
$end = @($told)[-1]
Check "the end line is $($end.up) s after the start" ($end.up -ge 600)
Say "lines of the whole app: $(Format-Whole $told)"
Test-Quiet $told
Remove-TestHook
Finish 'ITEM 4'
exit 0
