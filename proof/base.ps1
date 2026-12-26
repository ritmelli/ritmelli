# Beside the card: a test build of the base goes over the installed app, which opens and closes as in item 8, to see
# whether its journal holds the same fault of asyncio.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][string]$Base)
. "$PSScriptRoot\common.ps1"
$info, $setup = Read-Build $Build
if ($info.commit -ne $Base) { throw "the build is of $($info.commit), not $Base" }
Say "build $($info.version) of $($info.commit), with the reader of the mic setup: $('ritmelli.machine.aftermath.mic_setup' -in $info.modules)"
try {
  Set-TestHook
  Install $setup 0 "$env:RUNNER_TEMP\setup-base.log"
  Say "installed ritmelli.exe $((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion), of the commit $(Get-Content "$app\_internal\commit.txt")"
  Set-Draft 'base'
  for ($i = 1; $i -le 4 -or ($i -le 12 -and -not $script:asyncio); $i++) {
    $null = Invoke-Opening "the base, opening $i"
    Show-Asyncio "base, opening $i"
  }
} catch {
  Write-Host "FAILED at line $($_.InvocationInfo.ScriptLineNumber): $_"
  $script:bad += "$_"
} finally { Remove-TestHook }
Complete-Proof 'THE BASE'
