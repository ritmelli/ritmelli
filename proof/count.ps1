# Item 4: the exe of the Build, as its setup installed it, on a draft data folder. health.watching in run.err against the @rule( lines of the source.
param([Parameter(Mandatory)][string]$Exe)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
"exe: $Exe, $((Get-Item -LiteralPath $Exe).VersionInfo.ProductVersion)"
$pc = 'http://127.0.0.1:8799'
$files = @(git ls-files 'src/ritmelli/health/rules/*.py' | Where-Object { $_ -notmatch '_(test|measure)\.py$' })
$lines = @(Select-String -LiteralPath $files -Pattern '@rule(' -SimpleMatch)
$lines | ForEach-Object { "source: $($_.Path | Split-Path -Leaf):$($_.LineNumber) $($_.Line)" }
if ($lines.Count -lt 1) { throw 'no @rule( line in the source' }

$draft = Join-Path $env:RUNNER_TEMP 'draft'
$data = (New-Item -ItemType Directory -Force "$draft\local").FullName
$cache = (New-Item -ItemType Directory -Force "$draft\cache").FullName
$before = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
try {
  $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $data, $cache
  $p = Start-Process -FilePath $exe -WorkingDirectory (Split-Path $exe) -PassThru
  $null = $p.Handle
} finally {
  $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $before
}
$bad = @()
$listens = Wait-Until 90 { $p.HasExited -or (Get-Listeners '127.0.0.1') }
$shows = Wait-Until 60 { $p.Refresh(); $p.HasExited -or $p.MainWindowTitle }
# past the 90 s that the two rules of the filter wait
Start-Sleep 100
$p.Refresh()
"exited: $($p.HasExited); listens: $([bool]$listens); window: '$(if (-not $p.HasExited) { $p.MainWindowTitle })'"
if ($p.HasExited -or -not $listens) { $bad += 'the exe did not stay open' }
if (-not $p.HasExited) {
  $null = Send-Command $pc 'shutdown' -Timeout 10
  $clock = [Diagnostics.Stopwatch]::StartNew()
  if (-not $p.WaitForExit(30000)) { $bad += 'the exe did not close in 30 s'; Stop-Process -Id $p.Id -Force; $null = $p.WaitForExit(10000) }
  "closed with $($p.ExitCode) in $([math]::Round($clock.Elapsed.TotalSeconds, 1)) s"
  if ($p.ExitCode -ne 0) { $bad += "the exe closed with $($p.ExitCode)" }
}
Start-Sleep 2
$err = "$data\Ritmelli\logs\run.err"
'--- run.err'
Get-Content -LiteralPath $err -Encoding UTF8
'--- end of run.err'
$records = @(Get-Content -LiteralPath $err -Encoding UTF8 | ForEach-Object { if ($_ -match 'RECORD (\{.*\})$') { $Matches[1] | ConvertFrom-Json } })
$health = @($records | Where-Object kind -eq 'health')
$broke = @($records | Where-Object { $_.kind -eq 'fault' -and $_.where -eq 'health' })
"SUMMARY @rule( lines in the source: $($lines.Count); health records: $($health.Count), $(@($health | ForEach-Object { "$($_.code) rules $($_.numbers.rules)" }) -join ', '); faults of a rule: $($broke.Count)"
if ($health.Count -ne 1 -or $health[0].code -ne 'health.watching' -or $health[0].numbers.rules -ne $lines.Count) { $bad += 'health.watching does not say the number of rules of the source' }
if ($broke.Count) { $bad += 'a rule left a fault' }
if ($bad) { $bad | ForEach-Object { "WRONG $_" }; throw 'item 4: WRONG' }
'ITEM 4: OK'
exit 0
