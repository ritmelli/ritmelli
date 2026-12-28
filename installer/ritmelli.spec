import configparser
import os
import subprocess
from fnmatch import fnmatchcase

from PyInstaller.utils.hooks import collect_data_files, collect_submodules
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo,
                                                 VarStruct, VSVersionInfo)

VERSION = os.environ["RITMELLI_VERSION"]
version_file = os.path.join(workpath, "version.txt")
with open(version_file, "w", encoding="ascii") as f:
    f.write(VERSION)
commit_file = os.path.join(workpath, "commit.txt")
commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=SPECPATH, text=True, timeout=60).strip()
with open(commit_file, "w", encoding="ascii") as f:
    f.write(commit)
icon = os.path.join(SPECPATH, "ritmelli.ico")
filter_build = os.path.join(SPECPATH, os.pardir, "filter", "apo", "saida")
filter_files = [(os.path.join(filter_build, name), "microfone") for name in ("micfx.dll", "voz.dll", "micfx.sources")]
filter_files += [(os.path.join(SPECPATH, os.pardir, "filter", "abi", "ring.layout.json"), "microfone")]
data = collect_data_files(
    "ritmelli", includes=["**/messages.toml", "features/voice/effects/*.toml", "ports/voice_changer/voices.json"]
)
data += collect_data_files("ytmusicapi")
data += [(os.path.join(SPECPATH, "vendor", name), "bin") for name in ("deno.exe", "ffmpeg.exe")]
data += [(os.path.join(SPECPATH, "vendor", "downbeat.onnx"), "models")]
ui = os.path.join(SPECPATH, os.pardir, "ui")
page = Tree(os.path.join(ui, "src"), prefix=os.path.join("ui", "src"), excludes=["contract.d.ts"])
pytest_ini = configparser.ConfigParser()
pytest_ini.read(os.path.join(SPECPATH, os.pardir, "pytest.ini"), encoding="utf-8")
tests = pytest_ini["pytest"]["python_files"].split()

a = Analysis(
    [os.path.join(SPECPATH, os.pardir, "src", "ritmelli", "app.py")],
    runtime_hooks=[os.path.join(SPECPATH, "observe_reports.py")],
    datas=[(version_file, "."), (commit_file, "."), (icon, "icone"), (os.path.join(ui, "index.html"), "ui"),
           *filter_files, *data],
    hiddenimports=collect_submodules(
        "ritmelli", filter=lambda name: not any(fnmatchcase(f"{name.split('.')[-1]}.py", t) for t in tests)
    ) + ["pedalboard"],
)
modules_file = os.path.join(workpath, "modules.txt")
with open(modules_file, "w", encoding="ascii") as f:
    f.write("\n".join(sorted({"ritmelli.exe", *(os.path.basename(name) for name, _, _ in a.binaries)})))
a.datas += [("modules.txt", modules_file, "DATA")]
numbers = (*map(int, VERSION.split(".")), 0)
version = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[
        StringFileInfo([StringTable("041604B0", [
            StringStruct("CompanyName", "Behling Informática Ltda."),
            StringStruct("FileDescription", "Ritmelli"),
            StringStruct("FileVersion", VERSION),
            StringStruct("InternalName", "ritmelli"),
            StringStruct("LegalCopyright", "Software livre sob a GPLv3 / Free software under the GPLv3"),
            StringStruct("OriginalFilename", "ritmelli.exe"),
            StringStruct("ProductName", "Ritmelli"),
            StringStruct("ProductVersion", VERSION),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0416, 1200])]),
    ])

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ritmelli", console=False, version=version, icon=icon)
coll = COLLECT(exe, a.binaries, a.datas, page, name="ritmelli")
