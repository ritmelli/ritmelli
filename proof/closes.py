"""Opens the app of each tree given and closes it 0.6 s after its window shows, by turns, each time on a new data folder, and counts the faults that ask for a report."""

import collections
import ctypes
import json
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

ROUNDS, CLIENTS = int(sys.argv[1]), int(sys.argv[2])
TREES = [Path(each).resolve() for each in sys.argv[3:]]
NO_SOUND = {"devices_at_start", "open_devices"}  # A runner has no sound device, so these two fail at each start.
WM_SYSCOMMAND, SC_CLOSE = 0x112, 0xF060
user32 = ctypes.WinDLL("user32")
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
user32.FindWindowW.argtypes, user32.FindWindowW.restype = [wintypes.LPCWSTR, wintypes.LPCWSTR], wintypes.HWND
user32.IsWindowVisible.argtypes = [wintypes.HWND]


def client(stop: threading.Event) -> None:
    while not stop.is_set():
        with socket.socket() as one:
            one.settimeout(0.2)
            try:
                one.connect(("127.0.0.1", 8799))
                one.sendall(b"GET /api/contract HTTP/1.1\r\nHost: 127.0.0.1:8799\r\n\r\n")
            except OSError:
                pass


def closed_once(tree: Path, data: Path) -> tuple[float, list[dict]]:
    env = os.environ | {"PYTHONPATH": str(tree / "src"), "LOCALAPPDATA": str(data)}
    app = subprocess.Popen([Path(sys.executable).with_name("pythonw.exe"), "-m", "ritmelli.app"], env=env, cwd=tree)
    until = time.monotonic() + 60
    while not ((window := user32.FindWindowW(None, "Ritmelli")) and user32.IsWindowVisible(window)):
        assert app.poll() is None and time.monotonic() < until, "no window"
        time.sleep(0.005)
    time.sleep(0.6)
    stop = threading.Event()
    clients = [threading.Thread(target=client, args=(stop,), daemon=True) for _ in range(CLIENTS)]
    for each in clients:
        each.start()
    asked = time.monotonic()
    user32.PostMessageW(window, WM_SYSCOMMAND, SC_CLOSE, 0)
    try:
        code = app.wait(40)
    except subprocess.TimeoutExpired:
        stop.set()
        print("STILL OPEN after 40 s:", tree.name, data.name, flush=True)
        titles = []
        each_window = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def one(hwnd, _):
            text = ctypes.create_unicode_buffer(64)
            user32.GetWindowTextW(hwnd, text, 64)
            if user32.IsWindowVisible(hwnd) and text.value:
                titles.append((hwnd, text.value))
            return True
        user32.EnumWindows(each_window(one), 0)
        print("closed window", window, "visible windows", titles, flush=True)
        for log in sorted((data / "Ritmelli/logs").glob("*")):
            print("--", log.name, log.read_text("utf-8", "replace")[-2500:], flush=True)
        pids = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-Process pythonw).Id"], capture_output=True, encoding="utf-8").stdout.split()
        for pid in pids:
            dump = subprocess.run(["uvx", "py-spy", "dump", "--pid", pid], capture_output=True, encoding="utf-8", errors="replace")
            print("-- stacks of", pid, dump.stdout[-7000:], dump.stderr[-300:], flush=True)
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)], capture_output=True)
        return 40.0, []
    took = time.monotonic() - asked
    stop.set()
    for each in clients:
        each.join()
    told = [json.loads(line) for line in (data / "Ritmelli/logs/diagnostics.jsonl").read_text("utf-8").splitlines()]
    assert (code, told[-1]["kind"]) == (0, "end"), (code, told[-1])
    return took, [each for each in told if each["kind"] == "fault"]


times = collections.defaultdict[Path, list[float]](list)
opened, faults = collections.Counter[Path](), collections.Counter[tuple[Path, str]]()
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    for turn in range(ROUNDS * len(TREES)):
        tree, data = TREES[turn % len(TREES)], Path(folder) / str(turn)
        data.mkdir()
        took, kept = closed_once(tree, data)
        times[tree].append(took)
        print('ROW', turn, tree.name, round(took, 2), flush=True)
        opened[tree] += any(each["opens"] and each["where"] not in NO_SOUND for each in kept)
        faults.update({(tree, f"{each['where']} {each['fault']['type']} in {last['function']} of {last['file']}, opens {each['opens']}") for each in kept for last in each["fault"]["frames"][-1:]})
for tree in TREES:
    print(f"{tree.name}: {ROUNDS} closes with {CLIENTS} other clients, {opened[tree]} with a fault that opens a report, besides {' and '.join(sorted(NO_SOUND))}")
    for (of, name), count in sorted(faults.items()):
        if of == tree:
            print(f"  in {count} closes: {name}")
    print(f"  time to close: median {statistics.median(times[tree]):.2f} s, longest {max(times[tree]):.2f} s")
