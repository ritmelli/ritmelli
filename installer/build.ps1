# Freezes ritmelli.exe into dist\ritmelli with ritmelli.spec, by the PyInstaller of the
# build group, with our bootloaders in place of the ones it ships: the ready-made ones
# are the start of many malware files, and antivirus marks the app with them. First it
# builds the filter with the same version, its .pdb files and its sources digest. Then
# it downloads deno.exe, the ffmpeg.exe that v0.7.0 ships, built for audio alone, and the
# downbeat model of v0.7.0 into installer\vendor, each checked against its sha256 below.
# After the freeze, third_party.py writes the third-party notices into
# dist\TERCEIROS.txt, and voices.py writes dist\voices.iss, the list of the voice files,
# and dist\voices-license.txt, the license of the voices, downloaded and checked against
# its sha256 in the voice manifest. Last, it compiles ritmelli.iss into
# dist\Ritmelli-<version>-setup.exe.
# Usage: build.ps1 -Version <x.y.z> [-Channel test]
#   -Channel test makes a test build, 0.900.N, whose setup refuses a PC without the hook
param(
  [Parameter(Mandatory)][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version,
  [ValidateSet('test')][string]$Channel
)
$ErrorActionPreference = 'Stop'
# build_info.py names the channel by the version: the setup must do what it says
if ($Channel -eq 'test' -and $Version -notmatch '^0\.900\.\d+$') { throw "a test build is 0.900.N, not $Version" }
if ($Channel -ne 'test' -and $Version -match '^0\.900\.\d+$') { throw "$Version is the number of a test build: add -Channel test" }
# to change one: its URL and the sha256 of the file that URL gives
$Pinned = @{ Url = 'https://github.com/denoland/deno/releases/download/v2.9.8/deno-x86_64-pc-windows-msvc.zip'
             Sha = 'cba84b26e0df5ae7f74fc66b86a95b866872a86292ebd84fa1e959927edd93bf' },
          @{ Url = 'https://raw.githubusercontent.com/ritmelli/ritmelli/v0.7.0/instalador/ffmpeg/bin/ffmpeg.exe'
             Sha = 'ff8374f4d9830ac757ad478fb268c2cb051578ef2d69ffca005667ef1b5c728a' },
          @{ Url = 'https://raw.githubusercontent.com/ritmelli/ritmelli/v0.7.0/modelos/compasso.onnx'
             Sha = 'd2d833aecbc7dbd0da3bf7d519b32bffbc6673a6713cb8854333de4484e9cd5d' }
# without the progress bar, Invoke-WebRequest of PowerShell 5 downloads many times faster
$ProgressPreference = 'SilentlyContinue'

# PowerShell 5 makes each stderr line of a program an error: only the exit code counts
function Run($name, [scriptblock]$cmd) {
  $before = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  try { & $cmd 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $before }
  if ($LASTEXITCODE -ne 0) { throw "$name exited with $LASTEXITCODE" }
}
# Baixa downloads a file when it is missing or has another sha256, and checks the new one
. (Join-Path $PSScriptRoot 'msys2.ps1')

# a short path: inside a long one, a package path goes past the 260 characters of Windows
$env:UV_PROJECT_ENVIRONMENT = Join-Path $env:LOCALAPPDATA 'ritmelli-next-build'
$env:RITMELLI_VERSION = $Version
Push-Location (Split-Path $PSScriptRoot)
try {
  Run 'uv sync' { uv sync --locked --group build }
  # the .pdb come by the environment: a change in compila.bat would change micfx.sources, and the next setup would stop
  # the sound of each PC to replace the DLL. link reads _LINK_ after its command line, so /OPT turns back on what /DEBUG
  # turns off. /Zi would leave a vc140.pdb in filter\apo, and /PDBALTPATH keeps the folder of the build out of the DLLs
  $env:CL = '/Z7'
  $env:_LINK_ = '/DEBUG /INCREMENTAL:NO /OPT:REF /OPT:ICF /PDBALTPATH:%_PDB%'
  try { Run 'compila.bat' { cmd /c filter\apo\compila.bat $Version } } finally { Remove-Item Env:CL, Env:_LINK_ }
  Run 'sources digest' { uv run --no-sync python installer\build_info.py sources filter\apo\saida\micfx.sources }
  $ours = Join-Path $PSScriptRoot 'bootloader\bin'
  $venv = Join-Path $env:UV_PROJECT_ENVIRONMENT 'Lib\site-packages\PyInstaller\bootloader\Windows-64bit-intel'
  # uv links these files to its cache: a copy over the link would change the cache too
  Remove-Item (Join-Path $venv '*.exe')
  Copy-Item (Join-Path $ours '*.exe') $venv
  $runw = (Select-String (Join-Path $ours 'FONTE.txt') -Pattern '^([0-9a-f]{64})  runw\.exe$').Matches[0].Groups[1].Value
  $got = (Get-FileHash (Join-Path $venv 'runw.exe') -Algorithm SHA256).Hash
  if ($got -ne $runw) { throw "runw.exe in the venv has hash $got, not the $runw of FONTE.txt" }
  $vendor = New-Item -ItemType Directory -Force (Join-Path $PSScriptRoot 'vendor')
  # throwaway: a download that the server refuses is asked for again
  foreach ($p in $Pinned) { foreach ($try in 1..8) { try { $null = Baixa $p $vendor; break } catch { if ($try -eq 8) { throw }; "again: $_"; Start-Sleep 20 } } }
  Expand-Archive (Join-Path $vendor (Split-Path $Pinned[0].Url -Leaf)) $vendor -Force
  Copy-Item (Join-Path $vendor (Split-Path $Pinned[2].Url -Leaf)) (Join-Path $vendor 'downbeat.onnx')
  Run 'pyinstaller' { uv run --no-sync pyinstaller --noconfirm --log-level ERROR installer\ritmelli.spec }
  Get-Content dist\ritmelli\_internal\modules.txt
  & filter\apo\check_version.ps1 -Folder dist\ritmelli\_internal\microfone -Version $Version
  Run 'third_party.py' { uv run --no-sync python installer\third_party.py dist\ritmelli dist\TERCEIROS.txt }
  Run 'voices.py' { uv run --no-sync python installer\voices.py dist }
  # throwaway: the exe of the base too, which differs from this one only in the window port
  $base, $port, $twice = '9a538f9799049ac2345245d90512cee40926f713', 'src/ritmelli/ports/window/run.py', "$env:RUNNER_TEMP\twice"
  Run 'fetch the base' { git fetch -q --depth=1 origin $base }
  Run 'the port of the base' { git checkout -q $base -- $port }
  Run 'what the base changes' { git diff --stat HEAD; git diff HEAD -- $port }
  Run 'uv sync, base' { uv sync --locked --group build --reinstall-package ritmelli }
  Remove-Item (Join-Path $venv '*.exe')
  Copy-Item (Join-Path $ours '*.exe') $venv
  Run 'pyinstaller, base' { uv run --no-sync pyinstaller --noconfirm --log-level ERROR --distpath $twice --workpath "$twice\work" installer\ritmelli.spec }
  Copy-Item "$twice\ritmelli\ritmelli.exe" dist\ritmelli\_internal\base.bin
  Run 'the port of the head' { git checkout -q HEAD -- $port }
  Run 'uv sync, head' { uv sync --locked --group build --reinstall-package ritmelli }
  # the user folder first: .github/actions/inno-setup puts 6.7.3 there, and an older Inno
  # may not append to the uninstall log v0.7.0 left
  $iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" |
    Where-Object { Test-Path $_ } | Select-Object -First 1
  if (-not $iscc) { throw 'Inno Setup 6 is missing: winget install -e --id JRSoftware.InnoSetup' }
  $options = "/DVersion=$Version", "/DApp=$((Resolve-Path dist\ritmelli).Path)", "/O$((Resolve-Path dist).Path)"
  if ($Channel -eq 'test') { $options += '/DTestBuild' }
  Run 'ISCC' { & $iscc /Q @options installer\ritmelli.iss }
} finally { Pop-Location }
