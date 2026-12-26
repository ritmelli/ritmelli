# Item 4: the start line of the installed app. clean_machine.ps1 calls it at its end, with its last install still there.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][string]$Earlier)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$info, $package = Read-Build $Build
$Head = $env:GITHUB_SHA
$pc = 'http://127.0.0.1:8799'
$script:bad = @()
$os = (Get-CimInstance Win32_OperatingSystem).Version
"Windows says $os; cmd says $((cmd /c ver) -join '')"
"build-info.json: version $($info.version), commit $($info.commit), channel $($info.channel)"

function Check([string]$What, [bool]$Ok) {
  if ($Ok) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:bad += $What }
}

function Start-InDraft([string]$File, [string[]]$Argv, [string]$Draft) {
  $before = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  try {
    $env:LOCALAPPDATA = (New-Item -ItemType Directory -Force "$Draft\local").FullName
    $env:XDG_CACHE_HOME = (New-Item -ItemType Directory -Force "$Draft\cache").FullName
    $more = @{}
    if ($Argv) { $more = @{ ArgumentList = $Argv } }
    $p = Start-Process -FilePath $File -WorkingDirectory (Split-Path $File) -PassThru @more
    $null = $p.Handle
    $p
  } finally { $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $before }
}

# Opens the app, ends it as $How says, and gives the pid that listened on 8799.
function Invoke-Run([string]$File, [string[]]$Argv, [string]$Draft, [string]$How, [switch]$Twice) {
  $p = Start-InDraft $File $Argv $Draft
  $listener = Wait-Until 90 { Get-Listeners '127.0.0.1' | Select-Object -First 1 }
  if (-not $listener) {
    Get-ChildItem $Draft -Recurse -File -Include run.*, out.txt, err.txt | ForEach-Object { Write-Host "--- $($_.Name)"; Get-Content -LiteralPath $_.FullName -Tail 40 | Out-Host }
    throw "nothing listens on 8799 after 90 s; exited: $($p.HasExited)"
  }
  $id = [int]$listener.OwningProcess
  $running = Get-Process -Id $id
  $null = $running.Handle
  $ready = Wait-Until 60 { (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")).Out -eq '200' }
  if ($Twice) {
    $second = Start-InDraft $File $Argv $Draft
    if (-not $second.WaitForExit(20000)) { throw 'the second start did not exit in 20 s' }
    Write-Host "a second start exited with $($second.ExitCode)"
  }
  if ($How -eq 'kill') { Stop-Process -Id $id -Force } else { $null = Send-Command $pc 'shutdown' -Timeout 10 }
  if (-not $running.WaitForExit(30000)) { throw "the app did not exit in 30 s after $How" }
  Write-Host "opened as pid $id, window ready: $([bool]$ready), $How, exit code $($running.ExitCode)"
  $null = Wait-Until 15 { -not (Get-Listeners '127.0.0.1') }
  Start-Sleep 2
  Get-Process ritmelli, msedgewebview2 -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  $id
}

function Read-Journal([string]$Draft) {
  $file = "$Draft\local\Ritmelli\logs\diagnostics.jsonl"
  $raw = @(Get-Content -LiteralPath $file -Encoding UTF8)
  Write-Host "--- diagnostics.jsonl, $((Get-Item -LiteralPath $file).Length) bytes"
  $raw | ForEach-Object { Write-Host "  $($_.Substring(0, [math]::Min(420, $_.Length)))" }
  $raw | ForEach-Object { $_ | ConvertFrom-Json }
}

function Has($Record, [string]$Name) { @($Record.PSObject.Properties.Name) -contains $Name }

Set-TestHook
try {
  $app = (Get-ItemProperty -LiteralPath $Is1).InstallLocation.TrimEnd('\')
  $exe = Join-Path $app 'ritmelli.exe'
  "`n======== the journal of the two openings of clean_machine.ps1: the shutdown, then the window closed with a second start before it"
  $told = @(Read-Journal $Earlier)
  $both = @($told | Where-Object kind -eq 'start' | ForEach-Object { if ($null -eq $_.previous) { 'null' } else { $_.previous } }) -join ' '
  Check "previous: $both" ($both -eq 'null closed')
  "installed $((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion) in $app"

  "`n======== the installed app: closed, killed, closed"
  $draft = "$env:RUNNER_TEMP\draft-installed"
  $ids = @((Invoke-Run $exe @() $draft 'close' -Twice), (Invoke-Run $exe @() $draft 'kill'), (Invoke-Run $exe @() $draft 'close'))
  $told = @(Read-Journal $draft)
  $starts = @($told | Where-Object kind -eq 'start')
  Check "three start lines, though a second start came during the first run: $($starts.Count)" ($starts.Count -eq 3)
  Check "pid: $(@($starts.pid) -join ' '), and the processes were $($ids -join ' ')" ((@($starts.pid) -join ' ') -eq ($ids -join ' '))
  Check "windows: $(@($starts.windows) -join ' ')" (@($starts | Where-Object windows -ne $os).Count -eq 0)
  Check "version: $(@($starts.version) -join ' ')" (@($starts | Where-Object version -ne $info.version).Count -eq 0)
  Check "commit: $($starts[0].commit), the one of build-info.json and of the checkout" (@($starts | Where-Object commit -ne $info.commit).Count -eq 0 -and $info.commit -eq $Head)
  Check "channel: $(@($starts.channel) -join ' ')" (@($starts | Where-Object channel -ne 'test').Count -eq 0)
  $previous = @($starts | ForEach-Object { if ($null -eq $_.previous) { 'null' } else { $_.previous } }) -join ' '
  Check "previous: $previous" ($previous -eq 'null closed null')
  $ends = @($told | Where-Object kind -eq 'end' | ForEach-Object { "$($_.cause)/$($_.lost)" }) -join ' '
  Check "end lines, cause/lost: $ends" ($ends -eq 'closed/0 closed/0')

  "`n======== the installed app that a session link opens: closed, killed, closed"
  $link = @('--link', 'ritmelli://session/saturday-0123')
  $draft = "$env:RUNNER_TEMP\draft-link"
  $ids = @((Invoke-Run $exe $link $draft 'close'), (Invoke-Run $exe $link $draft 'kill'), (Invoke-Run $exe $link $draft 'close'))
  $told = @(Read-Journal $draft)
  $starts = @($told | Where-Object kind -eq 'start')
  Check "link, pid: $(@($starts.pid) -join ' '), and the processes were $($ids -join ' ')" ((@($starts.pid) -join ' ') -eq ($ids -join ' '))
  $previous = @($starts | ForEach-Object { if ($null -eq $_.previous) { 'null' } else { $_.previous } }) -join ' '
  Check "link, previous: $previous" ($previous -eq 'null closed null')
  $ends = @($told | Where-Object kind -eq 'end' | ForEach-Object { "$($_.cause)/$($_.lost)" }) -join ' '
  Check "link, end lines, cause/lost: $ends" ($ends -eq 'closed/0 closed/0')
  $faults = @($told | Where-Object kind -eq 'fault' | ForEach-Object { "$($_.fault.type)/opens $($_.opens)" } | Sort-Object -Unique) -join ' '
  Check "link, the only fault is the sound device this runner does not have: $faults" ($faults -eq 'NoDevice/opens False')
  $said = (Get-Content -LiteralPath (Join-Path $draft 'local\Ritmelli\logs\run.err') -Raw -Encoding UTF8)
  Check 'link, run.err has no Traceback' ($said -notmatch 'Traceback')

  "`n======== beyond the card: a file of the build that is missing"
  Rename-Item -LiteralPath "$app\_internal\commit.txt" 'commit.kept'
  try {
    $draft = "$env:RUNNER_TEMP\draft-missing"
    $null = Invoke-Run $exe @() $draft 'close'
    $told = @(Read-Journal $draft)
    "BEYOND: first line $($told[0].kind), has a version: $(Has $told[0] 'version'); second line $($told[1].kind) in $($told[1].where), $($told[1].fault.type)"
  } finally { Rename-Item -LiteralPath "$app\_internal\commit.kept" 'commit.txt' }
} finally {
  Remove-TestHook
}
if ($script:bad) { $script:bad | ForEach-Object { "WRONG $_" }; throw 'ITEM 4: WRONG' }
'ITEM 4: OK'
exit 0
