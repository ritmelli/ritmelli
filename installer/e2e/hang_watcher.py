"""Throwaway diagnosis: it reads each window of a ritmelli.exe, shown or hidden, on each desktop it can open,
and each ritmelli.exe that runs, until the stop file is there. For each spy-<pid>.ask, it writes what py-spy says."""

import contextlib
import ctypes
import getpass
import json
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

EXE = "ritmelli.exe"
WM_GETTEXT, SNAP_PROCESS, UOI_NAME = 0xD, 2, 2
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
Each = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
Named = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.LPWSTR, wintypes.LPARAM)
MAXIMUM_ALLOWED = 0x02000000


class Process(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("usage", wintypes.DWORD),
        ("pid", wintypes.DWORD),
        ("heap", ctypes.c_size_t),
        ("module", wintypes.DWORD),
        ("threads", wintypes.DWORD),
        ("parent", wintypes.DWORD),
        ("priority", wintypes.LONG),
        ("flags", wintypes.DWORD),
        ("name", wintypes.WCHAR * 260),
    ]


user32.EnumWindows.argtypes = [Each, wintypes.LPARAM]
user32.EnumWindowStationsW.argtypes = [Named, wintypes.LPARAM]
user32.OpenWindowStationW.argtypes = [wintypes.LPCWSTR, wintypes.BOOL, wintypes.DWORD]
user32.OpenWindowStationW.restype = wintypes.HANDLE
user32.SetProcessWindowStation.argtypes = [wintypes.HANDLE]
user32.EnumDesktopsW.argtypes = [wintypes.HANDLE, Named, wintypes.LPARAM]
user32.OpenDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
user32.OpenDesktopW.restype = wintypes.HANDLE
user32.SetThreadDesktop.argtypes = [wintypes.HANDLE]
user32.GetThreadDesktop.argtypes = [wintypes.DWORD]
user32.GetThreadDesktop.restype = wintypes.HANDLE
user32.EnumThreadWindows.argtypes = [wintypes.DWORD, Each, wintypes.LPARAM]
kernel32.Thread32First.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
kernel32.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
user32.EnumDesktopWindows.argtypes = [wintypes.HANDLE, Each, wintypes.LPARAM]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.EnumChildWindows.argtypes = [wintypes.HWND, Each, wintypes.LPARAM]
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_wchar_p,
    wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetProcessWindowStation.restype = wintypes.HANDLE
user32.GetUserObjectInformationW.argtypes = [
    wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Process)]
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Process)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class Thread(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("usage", wintypes.DWORD),
        ("tid", wintypes.DWORD),
        ("pid", wintypes.DWORD),
        ("base", wintypes.LONG),
        ("delta", wintypes.LONG),
        ("flags", wintypes.DWORD),
    ]


def threads(pids):
    snapshot = kernel32.CreateToolhelp32Snapshot(4, 0)
    each = Thread(size=ctypes.sizeof(Thread))
    found = []
    more = kernel32.Thread32First(snapshot, ctypes.byref(each))
    while more:
        if each.pid in pids:
            found.append(each.tid)
        more = kernel32.Thread32Next(snapshot, ctypes.byref(each))
    kernel32.CloseHandle(snapshot)
    return found


def station():
    name = ctypes.create_unicode_buffer(256)
    user32.GetUserObjectInformationW(
        user32.GetProcessWindowStation(), UOI_NAME, name, ctypes.sizeof(name), None
    )
    return name.value


def running():
    snapshot = kernel32.CreateToolhelp32Snapshot(SNAP_PROCESS, 0)
    each = Process(size=ctypes.sizeof(Process))
    found = set()
    more = kernel32.Process32FirstW(snapshot, ctypes.byref(each))
    while more:
        if each.name.lower() == EXE:
            found.add(each.pid)
        more = kernel32.Process32NextW(snapshot, ctypes.byref(each))
    kernel32.CloseHandle(snapshot)
    return found


def names(ask, *first):
    found = []

    def each(name, _):
        found.append(name)
        return True

    ask(*first, Named(each), 0)
    return found


def desktops():
    """Each desktop this process can open, with a handle to its station."""
    found = []
    mine = station(), user32.GetProcessWindowStation()
    others = [each for each in names(user32.EnumWindowStationsW) if each != mine[0]]
    stations = [mine] + [
        (each, user32.OpenWindowStationW(each, False, MAXIMUM_ALLOWED)) for each in others
    ]
    for name, handle in stations:
        if not handle or not user32.SetProcessWindowStation(handle):
            refused.add(name)
            continue
        for each in names(user32.EnumDesktopsW, handle):
            desktop = user32.OpenDesktopW(each, 0, False, MAXIMUM_ALLOWED)
            if desktop:
                found.append((f"{name}\\{each}", handle, desktop))
            else:
                refused.add(f"{name}\\{each}")
    user32.SetProcessWindowStation(mine[1])
    own = user32.GetThreadDesktop(kernel32.GetCurrentThreadId())
    return [(f"{mine[0]}\\its own desktop", mine[1], own), *found]


def shown(pids, places):
    found = []
    for place, handle, desktop in places:

        def each(window, _, place=place, handle=handle, desktop=desktop):
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
            total[place] = total.get(place, 0) + 1
            if owner.value in pids:
                found.append((window, owner.value, place, handle, desktop))
            return True

        ctypes.set_last_error(0)
        if not user32.EnumDesktopWindows(desktop, Each(each), 0):
            errors[f"EnumDesktopWindows {place}"] = ctypes.get_last_error()
        if desktop == places[0][2]:
            ctypes.set_last_error(0)
            if not user32.EnumWindows(Each(each), 0):
                errors["EnumWindows"] = ctypes.get_last_error()
            for tid in threads(pids):
                user32.EnumThreadWindows(tid, Each(each), 0)
    return found


def noted(pids, places, now, windows):
    for window, pid, place, handle, desktop in shown(pids, places):
        if window not in windows:
            time.sleep(0.2)
            user32.SetProcessWindowStation(handle)
            user32.SetThreadDesktop(desktop)
            windows[window] = {
                "pid": pid,
                "tid": user32.GetWindowThreadProcessId(window, None),
                "at": now,
                "place": place,
                "class": kind(window),
                "visible": bool(user32.IsWindowVisible(window)),
                "texts": texts(window),
            }


def sees_a_dialog_of_its_own(places):
    line = "import ctypes; ctypes.windll.user32.MessageBoxW(0, 'the text', 'the title', 0)"
    with subprocess.Popen([sys.executable, "-I", "-c", line]) as child:
        found = {}
        until = time.monotonic() + 15
        while time.monotonic() < until and not [w for w in found.values() if w["class"] == "#32770"]:
            noted({child.pid}, places, 0, found)
            time.sleep(0.1)
        child.kill()
    return list(found.values())


def kind(window):
    room = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(window, room, 256)
    return room.value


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


folder = Path(sys.argv[1])
began = time.monotonic()
refused, total, errors = set(), {}, {}
processes, windows, looks = {}, {}, 0
places = desktops()
tried = sees_a_dialog_of_its_own(places)
total.clear()
(folder / "ready").write_text(f"{getpass.getuser()} in {station()}", "utf-8")
told = 0


def spied(pid):
    said = []
    for more in ([], ["--native"], ["--nonblocking"]):
        argv = [sys.argv[2], "dump", "--pid", pid, *more]
        try:
            ran = subprocess.run(argv, capture_output=True, timeout=45)
            text = (ran.stdout + ran.stderr).decode("utf-8", "replace").strip()
            said.append(f"py-spy dump {' '.join(more)}: exit {ran.returncode}\n{text}")
        except (OSError, subprocess.TimeoutExpired) as error:
            said.append(f"py-spy dump {' '.join(more)}: {error}")
    return "\n".join(said)


while not (folder / "stop").exists() and time.monotonic() - began < 860:
    now = round(time.monotonic() - began, 2)
    pids = running()
    for pid in pids:
        processes.setdefault(pid, [now, now])[1] = now
    noted(pids, places, now, windows)
    looks += 1
    if len(windows) != told:
        with contextlib.suppress(OSError):
            (folder / "live.part").write_text(json.dumps({"windows": list(windows.values())}), "utf-8")
            (folder / "live.part").replace(folder / "live.json")
            told = len(windows)
    for ask in folder.glob("spy-*.ask"):
        ask.unlink()
        part = folder / f"{ask.stem}.part"
        part.write_text(spied(ask.stem.removeprefix("spy-")), "utf-8")
        part.replace(folder / f"{ask.stem}.txt")
    time.sleep(0.1)
seen = {
    "looks": looks,
    "places": [place for place, _, _ in places],
    "refused": sorted(refused),
    "errors": errors,
    "tried": tried,
    "others": {place: count // max(looks, 1) for place, count in total.items()},
    "processes": [
        {"pid": pid, "first": first, "last": last} for pid, (first, last) in processes.items()
    ],
    "windows": list(windows.values()),
}
(folder / "seen.part").write_text(json.dumps(seen), "utf-8")
(folder / "seen.part").rename(folder / "seen.json")
