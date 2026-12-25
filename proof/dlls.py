"""Items 1, 4 and 5 of the card over folders with micfx.dll and voz.dll.

dlls.py same <dumpbin> <before> <after>
dlls.py symbols <dumpbin> <llvm-symbolizer> <folder> found|missing
dlls.py folders <folder> none|some
"""

import re
import subprocess
import sys
from pathlib import Path

DLLS = {
    "micfx.dll": ("DllGetClassObject", "micfx.cpp"),
    "voz.dll": ("voz_usado", "voz.cpp"),
}
PAGE = 4096


def run(*args: str) -> str:
    done = subprocess.run(args, capture_output=True, text=True, errors="replace")
    if done.returncode:
        sys.exit(f"{args} exited with {done.returncode}: {done.stdout}{done.stderr}")
    return done.stdout


def exports(dumpbin: str, dll: Path) -> dict[str, tuple[int, int]]:
    out = run(dumpbin, "/nologo", "/exports", str(dll))
    rows = re.findall(r"^ +(\d+) +[0-9A-F]+ ([0-9A-F]{8}) (\w+)", out, re.M)
    return {name: (int(ordinal), int(rva, 16)) for ordinal, rva, name in rows}


def dependents(dumpbin: str, dll: Path) -> list[str]:
    out = run(dumpbin, "/nologo", "/dependents", str(dll))
    return sorted(re.findall(r"^ {4}(\S+\.dll)\s*$", out, re.M | re.I))


def sections(dumpbin: str, dll: Path) -> dict[str, int]:
    out = run(dumpbin, "/nologo", "/headers", str(dll))
    for line in re.findall(r"^.*Format: RSDS.*$", out, re.M):
        print(f"  {dll}: {line.strip()}")
    rows = re.findall(r"^ +(\.\w+) name\s+([0-9A-F]+) virtual size", out, re.M)
    return {name: int(size, 16) for name, size in rows}


def text_bytes(dll: Path) -> bytes:
    data = dll.read_bytes()
    pe = int.from_bytes(data[0x3C:0x40], "little")
    table = pe + 24 + int.from_bytes(data[pe + 20 : pe + 22], "little")
    for at in range(table, table + 40 * int.from_bytes(data[pe + 6 : pe + 8], "little"), 40):
        if data[at : at + 8].rstrip(b"\0") == b".text":
            size, _, raw, start = (
                int.from_bytes(data[at + n : at + n + 4], "little") for n in (8, 12, 16, 20)
            )
            return data[start : start + min(size, raw)]
    sys.exit(f"{dll} has no .text")


def same(dumpbin: str, before: Path, after: Path) -> bool:
    good = True
    for name in DLLS:
        old, new = (exports(dumpbin, folder / name) for folder in (before, after))
        names = [{n: o for n, (o, _) in each.items()} for each in (old, new)]
        needs = [dependents(dumpbin, folder / name) for folder in (before, after)]
        sizes = [sections(dumpbin, folder / name) for folder in (before, after)]
        code = [text_bytes(folder / name) for folder in (before, after)]
        apart = sizes[1][".text"] - sizes[0][".text"]
        differ = sum(a != b for a, b in zip(*code, strict=False))
        fine = (
            bool(names[0])
            and names[0] == names[1]
            and bool(needs[0])
            and needs[0] == needs[1]
            and abs(apart) <= PAGE
        )
        good = good and fine
        print(f"{name}: exports before {names[0]}")
        print(f"{name}: exports after  {names[1]}")
        print(f"{name}: dependents before {needs[0]}")
        print(f"{name}: dependents after  {needs[1]}")
        print(f"{name}: sections before {sizes[0]}")
        print(f"{name}: sections after  {sizes[1]}")
        print(
            f"{name}: .text {sizes[0]['.text']} -> {sizes[1]['.text']} bytes ({apart:+d}), "
            f"{differ} bytes differ, file "
            f"{(before / name).stat().st_size} -> {(after / name).stat().st_size}"
        )
        print(f"ITEM same {name}: {'PASS' if fine else 'FAIL'}")
    return good


def symbols(dumpbin: str, symbolizer: str, folder: Path, wanted: str) -> bool:
    good = True
    for name, (function, source) in DLLS.items():
        rva = exports(dumpbin, folder / name)[function][1]
        out = run(symbolizer, f"--obj={folder / name}", "--relative-address", hex(rva))
        fine = (source in out) == (wanted == "found")
        good = good and fine
        print(f"{name} {function} {rva:#x} -> {' | '.join(out.split(chr(10))).strip(' |')}")
        print(f"ITEM symbols {wanted} {folder} {name}: {'PASS' if fine else 'FAIL'}")
    return good


def folders(folder: Path, wanted: str) -> bool:
    good = True
    marks = ("\\a\\", "/a/", "\\_temp", "runneradmin", "\\filter\\apo", "/filter/apo")
    for name in DLLS:
        path = folder / name
        if not path.exists():
            continue
        data = path.read_bytes()
        texts = [
            each.decode(coding)
            for coding, pattern in (
                ("latin-1", rb"[\x20-\x7e]{4,}"),
                ("utf-16-le", rb"(?:[\x20-\x7e]\0){4,}"),
            )
            for each in re.findall(pattern, data)
        ]
        held = [t for t in texts if any(mark in t.lower() for mark in marks)]
        pdb = [t for t in texts if ".pdb" in t.lower()]
        drives = [t for t in texts if re.search(r"\b[a-z]:[\\/]", t, re.I)]
        fine = bool(held) == (wanted == "some")
        good = good and fine
        print(f"{path}: {len(texts)} strings; .pdb: {pdb}; with a drive: {drives}; of the runner: {held}")
        print(f"ITEM folders {wanted} {folder} {name}: {'PASS' if fine else 'FAIL'}")
    return good


def main(args: list[str]) -> bool:
    match args:
        case ["same", dumpbin, before, after]:
            return same(dumpbin, Path(before), Path(after))
        case ["symbols", dumpbin, symbolizer, folder, wanted]:
            return symbols(dumpbin, symbolizer, Path(folder), wanted)
        case ["folders", folder, wanted]:
            return folders(Path(folder), wanted)
        case _:
            sys.exit(__doc__)


sys.exit(0 if main(sys.argv[1:]) else 1)
