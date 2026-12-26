# The control of item 3, on the same exe as alone.ps1: each of the three parts, held from outside by a suspension of its
# thread alone, is told with its own code and its own thread. So the 10 min with no stall had the three parts on. The
# thread of the window is suspended while it reads messages, since Windows never says that one that waits for input hangs.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build
$draft = "$env:RUNNER_TEMP\draft-held"
$app = Open-App $exe $draft
Start-Sleep 20
$window = Get-Window $app
$threads = Read-Threads $app
$sound = @($threads | Where-Object Name -eq 'ritmelli-sound')
$loop = @($threads | Where-Object Name -like '*(run_until_complete)')
if ($sound.Count -ne 1 -or $loop.Count -ne 1) { throw "threads: $($threads.Name -join ', ')" }
Say "threads: window $($window.Thread), $($sound[0].Name) $($sound[0].Id), $($loop[0].Name) $($loop[0].Id)"

function Hold([string]$What, [uint32]$Thread, [int]$Seconds) {
  $handle = [Proof.Win]::OpenThread(2, $false, $Thread)
  if ($handle -eq [IntPtr]::Zero) { throw "no handle of the thread of the $What" }
  $asker = [Proof.Asker]::new($window.Handle)
  $before = if ($What -eq 'window') { [Proof.Busy]::Hold($window.Handle, $handle) } else { [Proof.Win]::SuspendThread($handle) }
  $clock = [Diagnostics.Stopwatch]::StartNew()
  Start-Sleep ($Seconds - 4)
  $answers, $hung = (Test-Answers), [Proof.Win]::IsHungAppWindow($window.Handle)
  Start-Sleep -Milliseconds ([math]::Max(0, $Seconds * 1000 - $clock.ElapsedMilliseconds))
  $after = [Proof.Win]::ResumeThread($handle)
  $null = [Proof.Win]::CloseHandle($handle)
  Say "$What held for $([math]::Round($clock.Elapsed.TotalSeconds, 2)) s (suspended before: $before, at the end: $after); in it the connection answers: $answers, the window hangs: $hung"
  Check "only the $What was held" ($before -eq 0 -and $after -eq 1 -and $answers -eq ($What -ne 'connection') -and $hung -eq ($What -eq 'window'))
  Start-Sleep 8
  $asker.Stop()
  if ($What -eq 'window') { $script:asked = $asker }
}

Hold 'window' $window.Thread 20
Hold 'connection' $loop[0].Id 15
Hold 'sound' $sound[0].Id 10
Close-App $app
$told = Read-Journal $draft
$stalls = Get-Stalls $told
$said = @($stalls | ForEach-Object { "$($_.kind) $($_.code)" }) -join ', '
Check "each part told once, and then its end: $said" ($said -eq 'stall stall.window, health stall.window, stall stall.connection, health stall.connection, stall stall.sound, health stall.sound')
foreach ($each in @($stalls | Where-Object kind -eq 'stall')) {
  $stuck = @($each.threads | Where-Object stuck)
  $wanted = switch ($each.code) { 'stall.sound' { $sound[0].Name } 'stall.connection' { $loop[0].Name } default { @($threads | Where-Object Id -eq $window.Thread)[0].Name } }
  Check "$($each.code) after $($each.numbers.seconds) s marks $(@($stuck.name) -join ', '), and its thread is $wanted" ($stuck.Count -eq 1 -and $stuck[0].name -eq $wanted)
}
foreach ($each in @($stalls | Where-Object kind -eq 'health')) { Say "$($each.code) over, lasted $($each.numbers.lasted_seconds) s" }
Test-Moments $told $asked
Test-Whole $told
Remove-TestHook
Finish 'ITEM 3, THE CONTROL'
exit 0
