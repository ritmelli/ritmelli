# One test build of the tree, by its own installer\build.ps1, with the build info that build.yml writes. Each build has a
# LOCALAPPDATA of its own, where build.ps1 puts its venv, so that two run at once.
param([Parameter(Mandatory)][string]$Tree, [Parameter(Mandatory)][string]$Version, [Parameter(Mandatory)][string]$Local, [Parameter(Mandatory)][string]$Out)
$ErrorActionPreference = 'Stop'
$null = New-Item -ItemType Directory -Force "$Local\Programs", $Out
$null = New-Item -ItemType Junction "$Local\Programs\Inno Setup 6" -Target "$env:LOCALAPPDATA\Programs\Inno Setup 6"
$env:LOCALAPPDATA = $Local
Set-Location $Tree
installer\build.ps1 -Version $Version -Channel test
$exe = (Resolve-Path dist\ritmelli\ritmelli.exe).Path
$p = Start-Process $exe -ArgumentList '--describe', "`"$Local\describe.json`"" -PassThru -Wait
if ($p.ExitCode -ne 0) { throw "--describe exited with $($p.ExitCode)" }
$env:UV_PROJECT_ENVIRONMENT = "$env:LOCALAPPDATA\ritmelli-next-build"
uv run --no-sync python installer\build_info.py "$Local\describe.json" dist\build-info.json dist\ritmelli\ritmelli.exe "dist\Ritmelli-$Version-setup.exe"
if ($LASTEXITCODE -ne 0) { throw "build_info.py exited with $LASTEXITCODE" }
Copy-Item dist\build-info.json, "dist\Ritmelli-$Version-setup.exe" $Out
"built $Version of $(git rev-parse HEAD)"
exit 0
