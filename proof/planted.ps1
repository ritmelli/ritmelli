# Item 2, on the installed app of the head with the plants of plant.py, one plant at a time.
param([Parameter(Mandatory)][string]$Build)
. "$PSScriptRoot\app.ps1"
$exe = Install-App $Build

function Get-Plant([string]$File) {
  $line = @(Select-String -LiteralPath "$PSScriptRoot\..\src\ritmelli\$File" -Pattern '^\s+time\.sleep\(30\)\r?$')
  if ($line.Count -ne 1) { throw "the plant is not one line of $File" }
  $line[0].LineNumber
}

# One stall told, with the planted line in the one stuck thread, and then its second line.
function Test-Planted($Told, [string]$Code, [string]$File, [string]$Function, [double[]]$Lasted) {
  $line = Get-Plant $File
  $stalls = Get-Stalls $Told
  Check "two lines of a stall, the stall and then its end: $(@($stalls | ForEach-Object { "$($_.kind) $($_.code)" }) -join ', ')" ((@($stalls.kind) -join ' ') -eq 'stall health')
  $stall, $over = $stalls
  Check "the stall: $($stall.code), opens $($stall.opens), after $($stall.numbers.seconds) s" ($stall.code -eq $Code -and $stall.opens -eq $true -and $stall.numbers.seconds -ge 5 -and $stall.numbers.seconds -lt 7)
  Say "the stall at $($stall.at), its end at $($over.at)"
  $stuck = @($stall.threads | Where-Object stuck)
  $last = @($stuck[0].frames)[-1]
  Check "one thread is stuck, $($stuck[0].name), at $($last.file):$($last.line) $($last.function), and the plant is line $line" ($stuck.Count -eq 1 -and $last.file -eq $File -and $last.function -eq $Function -and $last.line -eq $line)
  Check "the end: $($over.code), opens $($over.opens), over $($over.numbers.over), lasted $($over.numbers.lasted_seconds) s" ($over.code -eq $Code -and $over.opens -eq $false -and $over.numbers.over -eq $true -and $over.numbers.lasted_seconds -ge $Lasted[0] -and $over.numbers.lasted_seconds -le $Lasted[1])
  Check 'no fault of the watch' (@($Told | Where-Object where -eq 'stall-watch').Count -eq 0)
  Test-Whole $Told
}

foreach ($run in 1..3) {
$answers = $null
Write-Host "`n======== item 2: time.sleep(30), once, as the window is activated after it was minimized, run $run"
$draft = "$env:RUNNER_TEMP\draft-window-$run"
$null = New-Item -ItemType Directory -Force $draft
$arm = "$draft\arm"
$app = Open-App $exe $draft @{ PROOF_WINDOW = $arm }
Start-Sleep 15
$window = Get-Window $app
$null = [Proof.Win]::ShowWindowAsync($window.Handle, 6)
Check 'the window is minimized' ([bool](Wait-Until 10 { [Proof.Win]::IsIconic($window.Handle) }))
Start-Sleep 3
Check 'before the plant, Windows says that the window responds' (-not [Proof.Win]::IsHungAppWindow($window.Handle))
# Windows says it about 5 s after the hold begins, and the wait of 5 s runs from the next look. So a hold that begins 8 s before a power of two crosses it.
if ($run -eq 3) {
  $on = [Environment]::TickCount / 1000
  $power = [math]::Pow(2, [math]::Ceiling([math]::Log($on + 9, 2)))
  if ($power - $on -le 300) { Start-Sleep -Milliseconds (1000 * ($power - 8 - $on)) } else { Say "on for $on s, too far from $power s: this hold crosses no power of two" }
}
$asker = [Proof.Asker]::new($window.Handle)
$null = New-Item -ItemType File $arm
$null = [Proof.Win]::ShowWindowAsync($window.Handle, 9)
if (-not (Wait-Until 10 { -not (Test-Path -LiteralPath $arm) })) { throw 'no activation ran the plant' }
$clock = [Diagnostics.Stopwatch]::StartNew()
Say 'the plant holds the thread of the window'
$hung = $null
while ($clock.Elapsed.TotalSeconds -lt 28) {
  if ($null -eq $hung -and [Proof.Win]::IsHungAppWindow($window.Handle)) { $hung = $clock.Elapsed.TotalSeconds; Say "Windows says that the window does not respond, $([math]::Round($hung, 1)) s after the plant began" }
  if ($null -ne $hung -and $null -eq $answers) { $answers = Test-Answers; Check "the connection still answers: $answers" $answers }
  Start-Sleep -Milliseconds 100
}
Check 'Windows said that the window does not respond' ($null -ne $hung)
$ran = Wait-Until 20 { if (Test-Path -LiteralPath "$arm.ran") { Start-Sleep 1; Get-Content -LiteralPath "$arm.ran" -Raw | ConvertFrom-Json } }
Check "the plant ran for $($ran.held) s in the thread $($ran.thread) of Windows, and the window, of the thread $($window.Thread), was already listed: $($ran.listed)" ($ran.thread -eq $window.Thread -and $ran.listed -eq 1 -and $ran.held -ge 29.9)
Start-Sleep 10
Check 'after the plant, Windows says that the window responds' (-not [Proof.Win]::IsHungAppWindow($window.Handle))
$asker.Stop()
Close-App $app
$told = Read-Journal $draft
Test-Planted $told 'stall.window' 'ports/window/run.py' 'activated' @(22, 27)
Test-Moments $told $asker
}

Write-Host "`n======== item 2: time.sleep(30) in the handler of an HTTP request"
$draft = "$env:RUNNER_TEMP\draft-connection"
$app = Open-App $exe $draft @{ PROOF_REQUEST = '1' }
Start-Sleep 15
$window = Get-Window $app
Check 'before the plant, the connection answers' (Test-Answers)
$secret = 'planted-words-of-a-request'
$clock = [Diagnostics.Stopwatch]::StartNew()
$request = Start-Process curl.exe -ArgumentList '-s', '-m', '60', '-o', 'NUL', '-w', '%{http_code}', "$pc/api/contract?hold=$secret" -PassThru -WindowStyle Hidden -RedirectStandardOutput "$env:RUNNER_TEMP\held-request.txt"
$null = $request.Handle
Start-Sleep 15
$answers, $hungToo = (Test-Answers), [Proof.Win]::IsHungAppWindow($window.Handle)
Check "while it is held, the connection answers another request: $answers, and the window does not respond: $hungToo" (-not $answers -and -not $hungToo)
if (-not $request.WaitForExit(40000)) { throw 'the held request got no answer' }
$took = $clock.Elapsed.TotalSeconds
$status = "$(Get-Content -LiteralPath "$env:RUNNER_TEMP\held-request.txt" -Raw)".Trim()
Check "the held request was answered with $status after $([math]::Round($took, 1)) s" ($status -eq '200' -and $took -ge 29.9)
Start-Sleep 10
Close-App $app
Test-Planted (Read-Journal $draft) 'stall.connection' 'transports/http_local.py' 'served' @(28.5, 33)
$raw = Get-Content -LiteralPath "$draft\local\Ritmelli\logs\diagnostics.jsonl" -Raw -Encoding UTF8
Check 'the journal has no word of the request' (-not $raw.Contains($secret))
Remove-TestHook
Finish 'ITEM 2'
exit 0
