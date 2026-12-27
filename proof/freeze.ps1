# One test build of a tree, by its own installer\build.ps1, with the build info that build.yml writes. Its LOCALAPPDATA is its own, so that two run at once.
param([string]$Tree, [string]$Version, [string]$Local, [string]$Out)
$ErrorActionPreference = 'Stop'
$null = New-Item -ItemType Directory -Force "$Local\Programs", $Out
$null = New-Item -ItemType Junction "$Local\Programs\Inno Setup 6" -Target "$env:LOCALAPPDATA\Programs\Inno Setup 6"
$env:LOCALAPPDATA = $Local
Set-Location $Tree
installer\build.ps1 -Version $Version -Channel test
$p = Start-Process (Resolve-Path dist\ritmelli\ritmelli.exe).Path -ArgumentList '--describe', "`"$Local\describe.json`"" -PassThru -Wait
if ($p.ExitCode -ne 0) { throw "--describe exited with $($p.ExitCode)" }
$env:UV_PROJECT_ENVIRONMENT = "$Local\ritmelli-next-build"
uv run --no-sync python installer\build_info.py "$Local\describe.json" dist\build-info.json dist\ritmelli\ritmelli.exe "dist\Ritmelli-$Version-setup.exe"
if ($LASTEXITCODE -ne 0) { throw "build_info.py exited with $LASTEXITCODE" }
Copy-Item dist\build-info.json, "dist\Ritmelli-$Version-setup.exe" $Out
exit 0
