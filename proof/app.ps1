# The installed app of a build: installs it, opens it on a data folder of its own, asks it, closes it and reads its journal.
#Requires -RunAsAdministrator
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$pc = 'http://127.0.0.1:8799'
$bad = @()

function Check([string]$What, [bool]$Ok) {
  Write-Host "$(if ($Ok) { 'ok   ' } else { 'WRONG' }) $What"
  if (-not $Ok) { $script:bad += $What }
}

function Finish([string]$Item) {
  Remove-TestHook
  if ($bad) { throw "${Item}: WRONG: $($bad -join '; ')" }
  Write-Host "${Item}: OK"
}

function Install-App([string]$Build) {
  $info, $setup = Get-Build $Build
  Set-TestHook
  Install $setup 0 "$env:RUNNER_TEMP\setup.log"
  $exe = Join-Path (Get-ItemProperty -LiteralPath $Is1).InstallLocation 'ritmelli.exe'
  Write-Host "installed $exe, $((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion), commit $($info.commit)"
  $exe
}

function Open-App([string]$Exe, [string]$Draft, [hashtable]$With, [hashtable]$More = @{}) {
  $With += @{ LOCALAPPDATA = "$Draft\local"; XDG_CACHE_HOME = "$Draft\cache" }
  $null = New-Item -ItemType Directory -Force "$Draft\local", "$Draft\cache"
  $before = @{}
  foreach ($n in $With.Keys) { $before[$n] = [Environment]::GetEnvironmentVariable($n) }
  try {
    foreach ($n in $With.Keys) { [Environment]::SetEnvironmentVariable($n, $With[$n]) }
    $p = Start-Process -FilePath $Exe -WorkingDirectory (Split-Path $Exe) -PassThru @More
    $null = $p.Handle
  } finally { foreach ($n in $before.Keys) { [Environment]::SetEnvironmentVariable($n, $before[$n]) } }
  if (-not (Wait-Until 90 { Get-Listeners '127.0.0.1' | Where-Object OwningProcess -eq $p.Id })) { throw "the app does not listen on 8799; exited: $($p.HasExited)" }
  $ready = Wait-Until 60 { try { (Send-Command $pc 'focus_window' -Timeout 5).StatusCode -eq 200 } catch { $false } }
  Check "the app opened, with its window: $($More.ArgumentList)" ([bool]$ready)
  $p
}

# Closes the app by its command or by its window, and gives the seconds it took.
function Close-App($App, [string]$How = 'shutdown') {
  $clock = [Diagnostics.Stopwatch]::StartNew()
  if ($How -eq 'window') { $App.Refresh(); $null = $App.CloseMainWindow() } else { $null = Send-Command $pc 'shutdown' -Timeout 10 }
  if (-not $App.WaitForExit(60000)) { Stop-Process -Id $App.Id -Force; throw "the app did not exit in 60 s after $How" }
  $took = [math]::Round($clock.Elapsed.TotalSeconds, 1)
  Check "closed by $How in $took s, exit code $($App.ExitCode)" ($App.ExitCode -eq 0)
  Check 'no ritmelli.exe is left' ([bool](Wait-Until 20 { -not (Get-Process ritmelli -ErrorAction SilentlyContinue) }))
  $took
}

# Prints the journal, with only the stuck thread of a stall, and gives the lines of the stalls.
function Read-Stalls([string]$Draft) {
  $told = @(Get-Content "$Draft\local\Ritmelli\logs\diagnostics.jsonl" -Encoding UTF8 | ForEach-Object { $_ | ConvertFrom-Json })
  foreach ($each in $told) {
    $text = $each | Select-Object * -ExcludeProperty threads | ConvertTo-Json -Compress -Depth 9
    Write-Host "  $($text.Substring(0, [math]::Min(400, $text.Length)))"
    foreach ($t in @($each.threads | Where-Object stuck)) {
      Write-Host "    stuck: $($t.name): $(($t.frames | Select-Object -Last 3 | ForEach-Object { "$($_.file):$($_.line) $($_.function)" }) -join ' > ')"
    }
  }
  $end = $told[-1]
  Check "the journal is whole: $($told[0].kind), then $($end.kind) $($end.cause), lost $($end.lost)" ($told[0].kind -eq 'start' -and $end.kind -eq 'end' -and $end.cause -eq 'closed' -and $end.lost -eq 0)
  Check 'no fault of the watch' (-not ($told | Where-Object where -eq 'stall-watch'))
  $told | Where-Object { $_.kind -eq 'stall' -or $_.code -like 'stall.*' }
}

# Sends a command and does not wait for its answer, which goes to $Draft\<name>.txt, with its code and its seconds in <name>.said.
function Send-Later([string]$Draft, [string]$Name, [string]$Json) {
  [IO.File]::WriteAllText("$Draft\$Name.json", $Json)
  $argv = '-s', '-m', '100', '-o', "`"$Draft\$Name.txt`"", '-w', '"%{http_code} %{time_total}"', '-H', '"Content-Type: application/json"', '-d', "`"@$Draft\$Name.json`"", "$pc/api/command/$Name"
  $sent = Start-Process curl.exe -ArgumentList $argv -PassThru -WindowStyle Hidden -RedirectStandardOutput "$Draft\$Name.said"
  $null = $sent.Handle
  $sent
}
