# Installs the setup that the Build of this PR made, with test_build.ps1, and runs window.py on its exe.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][string]$What)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$info, $setup = Get-Build $Build
Set-TestHook
Install $setup 0 "$env:RUNNER_TEMP\setup.log"
$exe = Join-Path (Get-ItemProperty -LiteralPath $Is1).InstallLocation.TrimEnd('\') 'ritmelli.exe'
$base = Join-Path (Split-Path $exe) '_internal\base.bin'
Write-Host "installed $exe, $((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion), commit $($info.commit)"
Get-FileHash -LiteralPath $exe, $base | ForEach-Object { Write-Host "$($_.Hash) $($_.Path)" }
$ErrorActionPreference = 'Continue'
python --version
python -m pip install -q --disable-pip-version-check --target "$env:RUNNER_TEMP\pip" aiohttp==3.14.5
$env:PYTHONPATH = "$env:RUNNER_TEMP\pip"
python "$PSScriptRoot\window.py" $What $exe $base
$code = $LASTEXITCODE
Remove-TestHook
exit $code
