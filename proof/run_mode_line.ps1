# Item 6: runs the two lines of installer/e2e/run_mode.ps1 that read run.log, taken from the script, on lines of run.log.
$ErrorActionPreference = 'Stop'
$source = @(Get-Content -LiteralPath installer/e2e/run_mode.ps1)
$at = @(0..($source.Count - 1) | Where-Object { $source[$_] -like '*logs\run.log" -TotalCount 1' })
if ($at.Count -ne 1) { throw "$($at.Count) lines of run_mode.ps1 read run.log, not one" }
$code = $source[$at[0]], $source[$at[0] + 1] -join "`n"
"lines $($at[0] + 1) and $($at[0] + 2) of run_mode.ps1, in PowerShell $($PSVersionTable.PSVersion):"
$code
$block = [scriptblock]::Create($code)
$rite = @{ draft = Join-Path ([IO.Path]::GetTempPath()) "run-mode-line-$PID" }
$Memory = ''
$logs = New-Item -ItemType Directory -Force (Join-Path $rite.draft 'local\Ritmelli\logs')
$file = Join-Path $logs 'run.log'
$wrong = 0
function Test-Line([string]$Said, [bool]$Passes) {
  $refused = ''
  try { . $block } catch { $refused = "$_" }
  $passed = -not $refused
  "$(if ($passed -eq $Passes) { 'as asked' } else { 'WRONG' }): '$Said' $(if ($passed) { 'passes' } else { "fails: $refused" })"
  if ($passed -ne $Passes) { $script:wrong++ }
}
$cases = [ordered]@{
  '2026-12-28T14:03:11-03:00 in memory: ' = $true
  'in memory: x' = $false
  'in memory: ' = $false
  '2026-12-28T14:03:11-03:00 in memory: x' = $false
}
foreach ($said in $cases.Keys) {
  [IO.File]::WriteAllText($file, "$said`r`nthe next line`r`n")
  Test-Line $said $cases[$said]
}
Remove-Item -LiteralPath $file
uv run python -c "import sys; from pathlib import Path; from ritmelli.transports.run_log import logged; logged(Path(sys.argv[1])); print('in memory:', '')" "$logs"
if ($LASTEXITCODE -ne 0) { throw "the app code exited with $LASTEXITCODE" }
Test-Line "as the app writes it: $(Get-Content -LiteralPath $file -TotalCount 1)" $true
Remove-Item -Recurse -Force -LiteralPath $rite.draft
if ($wrong) { 'ITEM 6 FAILS'; exit 1 }
'ITEM 6 PASSES'
exit 0
