"""Item 2: the built exe of the head and of main, side by side, opened as the app opens a
child. It reads each visible window of the process, and the text of its controls."""

import ctypes
import json
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

from ritmelli.ports.process.child import open_child

HEAD = "a2ee08298774e1353ef4c6bbe6ad79801c88f881"
BASE = "7b6551b28ac611008179b0a2ff2517a13a73f74c"
STAYS_S = 15
WM_GETTEXT, WM_CLOSE = 0xD, 0x10
user32 = ctypes.WinDLL("user32")
Each = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [Each, wintypes.LPARAM]
user32.EnumChildWindows.argtypes = [wintypes.HWND, Each, wintypes.LPARAM]
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_wchar_p,
    wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
wrong = []


def check(holds, what):
    print(f"  {'ok   ' if holds else 'WRONG'} {what}", flush=True)
    if not holds:
        wrong.append(what)


def windows(pid):
    found = []

    def each(window, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(window):
            found.append(window)
        return True

    user32.EnumWindows(Each(each), 0)
    return found


def text(window):
    room = ctypes.create_unicode_buffer(8192)
    user32.SendMessageTimeoutW(window, WM_GETTEXT, 8192, room, 2, 2000, None)
    return room.value


def texts(window):
    said = [text(window)]

    def each(control, _):
        said.append(text(control))
        return True

    user32.EnumChildWindows(window, Each(each), 0)
    return [each for each in said if each.strip()]


def opened(exe, args, line):
    out, err = [], []
    began = time.monotonic()
    child = open_child([str(exe), *args], out.append, err.append, None)
    if line:
        child.send(line)
    seen = None
    while child.wait(0) is None and time.monotonic() - began < STAYS_S:
        shown = windows(child.pid)
        if shown and seen is None:
            seen = time.monotonic() - began
        time.sleep(0.02)
    seconds, code = time.monotonic() - began, child.wait(0)
    said = [texts(each) for each in windows(child.pid)]
    if code is None:
        for each in windows(child.pid):
            user32.PostMessageW(each, WM_CLOSE, 0, 0)
        closed = child.wait(10)
        print(f"  | closed by hand, it exits with {closed}")
        child.kill()
    time.sleep(0.5)
    return seconds, code, seen, said, err


def ends(what, exe, args, line, where):
    seconds, code, seen, _, err = opened(exe, args, line)
    print(f"  | {what}: exit {code} in {seconds:.2f} s, window {seen}")
    for each in err:
        print(f"  | stderr: {each[:420]}")
    told = [json.loads(each.partition(" ")[2]) for each in err if each.startswith("fault ")]
    check(code == 70 and seconds < 5, f"{what}: the exe of the head exits with 70 in less than 5 s")
    check(seen is None, f"{what}: it showed no window")
    check(len(err) == 1 and len(told) == 1 and told[0]["where"] == where, f"{what}: one fault line, of {where}")
    return told[0]


def stays(what, exe, args, line):
    seconds, code, seen, said, err = opened(exe, args, line)
    print(f"  | {what}: exit {code} after {seconds:.1f} s, first window at {seen and round(seen, 2)} s, {len(err)} lines in the stderr")
    for each in said:
        print(f"  | window {each[0]!r}")
        for more in "\n".join(each[1:]).splitlines():
            print(f"  |   {more}")
    check(code is None and seen is not None, f"{what}: the exe of main shows a window, and still runs after {STAYS_S} s")
    check(not [each for each in err if each.startswith("fault ")], f"{what}: it writes no fault line")


head, main = (Path(each).resolve() for each in sys.argv[1:3])
for name, exe, commit in (("head", head, HEAD), ("main", main, BASE)):
    said = (exe.parent / "_internal" / "commit.txt").read_text("ascii").strip()
    check(said == commit, f"the exe of the {name} is of the commit {said}")

print("== ITEM 2: --source youtube, with the line x")
source = ["--source", "youtube"]
for turn in range(3):
    fault = ends(f"head, run {turn + 1}", head, source, "x", "source")
    files = [f"{each['file']}:{each['line']}" for each in fault["fault"]["frames"]]
    check(fault["fault"]["type"] == "JSONDecodeError" and any(each.startswith("sources/child.py:") for each in files), f"a JSONDecodeError through {' > '.join(files)}")
stays("main", main, source, "x")

print("== beyond the card: --voice-changer, with a layout file that is not there")
folder = Path(tempfile.mkdtemp())
(folder / "voz.json").write_text('{"tom_hz": 200.0}', "utf-8")
config = {"voice_engine": str(folder), "voice": str(folder), "speaker_hz": None, "layout": str(folder / "none.json")}
changer = ["--voice-changer", json.dumps(config)]
fault = ends("head", head, changer, None, "voice-changer")
check(str(folder) not in json.dumps(fault) and "none.json" not in json.dumps(fault), "the line holds no folder and no file of the layout")
stays("main", main, changer, None)
print(f"== {'ALL OK' if not wrong else f'WRONG: {wrong}'}")
sys.exit(bool(wrong))
