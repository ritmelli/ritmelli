import ctypes
import re
import subprocess
import sys
from ctypes import POINTER, c_uint, c_ushort, c_void_p
from pathlib import Path
from typing import Any

FOLDER = Path("src/ritmelli/ports/win_volume")
FAKES = [FOLDER / name for name in ("mic_mute_test.py", "run_test.py")]
TESTS = [path.as_posix() for path in (*FAKES, FOLDER / "volume_test.py")]
BEFORE = "8568efdc447780a8916ad74aa96d31229cc13a82"
TEXTS_READ = 37
COUNTED = re.compile(
    r"^texts: (\d+), allocated before: (\d+), allocated after: (\d+), types: (.*)$", re.M
)


def count() -> int:
    import pytest

    kernel32, own = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ole32")
    kernel32.GetProcessHeap.restype = c_void_p
    kernel32.HeapValidate.argtypes = [c_void_p, c_uint, c_void_p]
    own.CoTaskMemFree.argtypes = [c_void_p]
    heap = kernel32.GetProcessHeap()

    def allocated(address: int | None) -> bool:
        return bool(address) and bool(kernel32.HeapValidate(heap, 0, address))

    text = c_void_p()
    ctypes.windll.shlwapi.SHStrDupW("a text of the control", ctypes.byref(text))
    held = allocated(text.value)
    own.CoTaskMemFree(text)
    print(f"control: allocated {held}, and once freed {allocated(text.value)}")
    if (held, allocated(text.value)) != (True, False):
        print("HeapValidate cannot tell a freed text here")
        return 1

    shared = ctypes.windll.ole32
    clear = shared.PropVariantClear
    texts: list[tuple[int, bool, bool]] = []
    empty: list[int] = []

    def measured(value: Any) -> int:
        kind = ctypes.cast(value, POINTER(c_ushort))[0]
        address = ctypes.cast(value, POINTER(c_void_p))[1]
        before = allocated(address)
        result: int = clear(value)
        if address:
            texts.append((kind, before, allocated(address)))
        else:
            empty.append(kind)
        return result

    shared.PropVariantClear = measured
    code = int(pytest.main(["-q", *TESTS]))
    kinds = sorted({kind for kind, _, _ in texts})
    before, after = (sum(row[at] for row in texts) for at in (1, 2))
    print(
        f"\ntexts: {len(texts)}, allocated before: {before}, "
        f"allocated after: {after}, types: {kinds}"
    )
    print(f"empty properties: {len(empty)}, types: {sorted(set(empty))}")
    return code


def counted(name: str) -> tuple[int, int, int, str]:
    done = subprocess.run(
        ["uv", "run", "python", __file__, "count"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=120,
    )
    text = done.stdout.decode("utf-8", "replace").replace("\r", "")
    print(f"##### {name}\n{text.strip()}\nexit {done.returncode}\n")
    found = COUNTED.search(text)
    if done.returncode or found is None:
        return 0, 0, 0, "failed"
    texts, before, after, kinds = found.groups()
    return int(texts), int(before), int(after), kinds


def of_before(path: Path) -> bytes:
    show = ["git", "show", f"{BEFORE}:{path.as_posix()}"]
    done = subprocess.run(show, capture_output=True, timeout=60)
    if done.returncode:
        fetch = ["git", "fetch", "-q", "--depth=1", "origin", BEFORE]
        subprocess.run(fetch, check=True, timeout=120)
        done = subprocess.run(show, capture_output=True, check=True, timeout=60)
    return done.stdout


def main() -> int:
    now = {path: path.read_bytes() for path in FAKES}
    old = {path: of_before(path) for path in FAKES}
    texts, before, after, kinds = counted("the fakes of now")
    good = texts == TEXTS_READ and (before, after, kinds) == (texts, 0, "[31]")
    try:
        for path, source in old.items():
            path.write_bytes(source)
        texts, before, after, kinds = counted(f"the fakes of {BEFORE[:7]}")
    finally:
        for path, source in now.items():
            path.write_bytes(source)
    good = good and texts == TEXTS_READ and (before, after, kinds) == (texts, texts, "[0]")
    print("as the card says" if good else "WRONG")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(count() if sys.argv[1:] == ["count"] else main())
