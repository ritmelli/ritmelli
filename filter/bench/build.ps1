# Builds bench.dll, which the tests of this folder and compare.py load: bench.cpp, with a filter inside it. The sources
# of the filter come from filter\apo, or from the folder -Apo names, and the DLL goes to bench\out beside that folder.
# A folder with no raw_voice.h takes the one of filter\apo, for the tests that call the raw voice area by itself.
# It needs what filter\apo\compila.bat needs.
param([string]$Apo = "$PSScriptRoot\..\apo")
$ErrorActionPreference = 'Stop'
$Apo = Resolve-Path $Apo
$installer = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer'
$vcvars = & "$installer\vswhere.exe" -latest -products * -find VC\Auxiliary\Build\vcvars64.bat
if (-not $vcvars) { throw 'vswhere found no Visual Studio with the C++ tools' }
$cl = "cl /nologo /O2 /EHsc /W4 /MT /std:c++17 /DUNICODE /D_UNICODE /LD /I `"$Apo`" /I `"$PSScriptRoot\..\apo`" `"$PSScriptRoot\bench.cpp`""
$libs = 'audiobaseprocessingobject.lib audiomediatypecrt.lib legacy_stdio_definitions.lib ole32.lib propsys.lib advapi32.lib user32.lib'
$null = New-Item -ItemType Directory -Force "$Apo\..\bench\out"
Push-Location "$Apo\..\bench\out"
try { cmd /s /c "`"$vcvars`" >nul && $cl /link $libs" } finally { Pop-Location }
if ($LASTEXITCODE) { throw "cl exited with $LASTEXITCODE" }
