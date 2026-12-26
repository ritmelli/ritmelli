# Installs the setup that the Build of this PR made, with test_build.ps1, and runs installed.py on its exe.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\installer\e2e\test_build.ps1"
$info, $setup = Get-Build $Build
Set-TestHook
Install $setup 0 "$env:RUNNER_TEMP\setup.log"
$exe = Join-Path (Get-ItemProperty -LiteralPath $Is1).InstallLocation.TrimEnd('\') 'ritmelli.exe'
Write-Host "installed $exe, $((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion), commit $($info.commit), sha256 $((Get-FileHash -LiteralPath $exe).Hash)"
$ErrorActionPreference = 'Continue'
python --version
python -m pip install -q --disable-pip-version-check --target "$env:RUNNER_TEMP\pip" aiohttp==3.14.5
$env:PYTHONPATH = "$env:RUNNER_TEMP\pip"
python "$PSScriptRoot\installed.py" $exe
$code = $LASTEXITCODE
Remove-TestHook
exit $code
