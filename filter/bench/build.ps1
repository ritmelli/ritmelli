# Builds out\bench.dll, which the tests of this folder load: bench.cpp, with the filter of filter\apo inside it.
# It needs what filter\apo\compila.bat needs.
$ErrorActionPreference = 'Stop'
$installer = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer'
$vcvars = & "$installer\vswhere.exe" -latest -products * -find VC\Auxiliary\Build\vcvars64.bat
if (-not $vcvars) { throw 'vswhere found no Visual Studio with the C++ tools' }
$cl = 'cl /nologo /O2 /EHsc /W4 /MT /std:c++17 /DUNICODE /D_UNICODE /LD ..\bench.cpp'
$libs = 'audiobaseprocessingobject.lib audiomediatypecrt.lib legacy_stdio_definitions.lib ole32.lib propsys.lib advapi32.lib user32.lib'
$null = New-Item -ItemType Directory -Force "$PSScriptRoot\out"
Push-Location "$PSScriptRoot\out"
try { cmd /s /c "`"$vcvars`" >nul && $cl /link $libs" } finally { Pop-Location }
if ($LASTEXITCODE) { throw "cl exited with $LASTEXITCODE" }
