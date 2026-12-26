"""Throwaway measure. Opens the app on a new data folder and closes it some time after its window shows, main and this change by turns, and counts the errors that the journal and run.err keep."""

import ctypes
import json
import os
import random
import subprocess
import sys
import socket
import tempfile
import threading
import time
import traceback
from collections import Counter
from ctypes import wintypes
from pathlib import Path

SHARD = 3
MAIN = "bc9a0bc456821b10f77ad282c350b667176bdf16"
OURS = "943793147b8972952dd162f75622b1b53c24b126"
WAITS = (1.0,)
TIMES = 15
RUN = "src/ritmelli/transports/run.py"
FIX = (
    ("async def _closed(", '''def _late_page(loop: asyncio.AbstractEventLoop, broke: dict[str, object], /) -> None:
    """A page that connects as the server closes is no error of the app."""
    if not isinstance(broke.get("exception"), AssertionError):
        loop.default_exception_handler(broke)


async def _closed('''),
    ("    await closing\n    await runner.cleanup()\n", "    await closing\n    asyncio.get_running_loop().set_exception_handler(_late_page)\n    await runner.cleanup()\n"),
)
WM_SYSCOMMAND, SC_CLOSE = 0x112, 0xF060
DEVICES = {"devices_at_start", "open_devices"}

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
EACH = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
temp = Path(os.environ["RUNNER_TEMP"])


def say(*what: object) -> None:
    print(time.strftime("%H:%M:%S", time.gmtime()), *what, flush=True)


def titled() -> list[int]:
    found = []

    def one(hwnd, _):
        text = ctypes.create_unicode_buffer(64)
        user32.GetWindowTextW(hwnd, text, 64)
        if text.value == "Ritmelli" and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(EACH(one), 0)
    return found


def git(*what: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *what], cwd=cwd, check=True, capture_output=True, encoding="utf-8").stdout.strip()


def tree(name: str, commit: str, *swaps: tuple[str, str]) -> Path:
    where = temp / f"tree-{name}"
    git("worktree", "add", "--detach", str(where), commit)
    if swaps:
        text = (where / RUN).read_text("utf-8")
        for old, new in swaps:
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        (where / RUN).write_text(text, "utf-8", newline="\n")
        print(git("diff", cwd=where), flush=True)
    say(name, git("rev-parse", "HEAD", cwd=where))
    return where


def knock(stop: threading.Event) -> None:
    """Another page of the same PC that connects without a pause, as the one of the app does while it loads."""
    while not stop.is_set():
        with socket.socket() as one:
            one.settimeout(0.2)
            try:
                one.connect(("127.0.0.1", 8799))
                one.sendall(b"GET /api/contract HTTP/1.1\r\nHost: 127.0.0.1:8799\r\n\r\n")
            except OSError:
                pass


def once(where: Path, wait: float, knocked: bool = False) -> dict:
    """One open and one close. up is the seconds since the app started, as the journal counts them."""
    draft = Path(tempfile.mkdtemp(prefix="draft-", dir=temp))
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"} | {"PYTHONPATH": str(where / "src")}
    for name, folder in (("LOCALAPPDATA", "local"), ("XDG_CACHE_HOME", "cache")):
        (draft / folder).mkdir()
        env[name] = str(draft / folder)
    began = time.monotonic()
    opened = subprocess.Popen([str(Path(sys.executable).with_name("pythonw.exe")), "-m", "ritmelli.app"], env=env, cwd=where, creationflags=subprocess.DETACHED_PROCESS)
    while not (found := titled()):
        if time.monotonic() - began > 60 or opened.poll() is not None:
            opened.kill()
            raise RuntimeError(f"no window; exit {opened.poll()}")
        time.sleep(0.005)
    shown = time.monotonic() - began
    time.sleep(wait)
    stop = threading.Event()
    clients = [threading.Thread(target=knock, args=(stop,), daemon=True) for _ in range(4 if knocked else 0)]
    for each in clients:
        each.start()
    user32.PostMessageW(found[0], WM_SYSCOMMAND, SC_CLOSE, 0)
    asked = time.monotonic()
    try:
        code = opened.wait(40)
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(opened.pid)], capture_output=True)
        code = None
    took = time.monotonic() - asked
    stop.set()
    for each in clients:
        each.join()
    logs = draft / "local" / "Ritmelli" / "logs"
    told = [json.loads(line) for line in (logs / "diagnostics.jsonl").read_text("utf-8").splitlines()]
    err = (logs / "run.err").read_text("utf-8", "replace") if (logs / "run.err").exists() else ""
    time.sleep(0.5)
    return {
        "shown": round(shown, 2), "exit": code, "took": round(took, 2), "end": told[-1].get("cause"), "end_up": told[-1].get("up"),
        "faults": [each for each in told if each["kind"] == "fault" and each["where"] not in DEVICES], "err": err,
    }


if __name__ == "__main__":
    say(f"part {SHARD}: python {sys.version}")
    git("fetch", "-q", "--depth=1", "origin", MAIN, OURS)
    arms = {"main": tree("main", MAIN), "ours": tree("ours", OURS)}
    fixed = arms["main with the candidate"] = tree("fixed", MAIN, *FIX)
    race = str(Path(__file__).with_name("race.py").resolve())
    for name, where in (("main", arms["main"]), ("ours", arms["ours"]), ("main with the candidate", fixed)):
        say(f"---- the race forced, {name}")
        done = subprocess.run([sys.executable, race], env=os.environ | {"PYTHONPATH": str(where / "src")}, cwd=where, capture_output=True, encoding="utf-8", errors="replace", timeout=600)
        print(done.stdout[-6000:], done.stderr[-3000:] if done.returncode else "", f"exit {done.returncode}", flush=True)
    for name, where in arms.items():
        once(where, 2.0)
        say(f"{name} opened once, not counted")
    turns = [(name, wait) for name in arms for wait in WAITS for _ in range(TIMES)]
    random.Random(SHARD).shuffle(turns)
    kept: set[tuple[str, str]] = set()
    counts: Counter[tuple[str, float, str]] = Counter()
    for turn, (name, wait) in enumerate(turns, 1):
        try:
            got = once(arms[name], wait, knocked=True)
        except Exception:
            traceback.print_exc(file=sys.stdout)
            counts[name, wait, "broke"] += 1
            continue
        types = [(each["where"], each["fault"]["type"], each["opens"]) for each in got["faults"]]
        counts[name, wait, "closes"] += 1
        for each in {kind for _, kind, _ in types}:
            counts[name, wait, each] += 1
        print("ROW", json.dumps({"part": SHARD, "turn": turn, "arm": name, "wait": wait, "faults": types, "ups": [each["up"] for each in got["faults"]], **{k: got[k] for k in ("shown", "exit", "took", "end", "end_up")}}), flush=True)
        for each in got["faults"]:
            if (name, each["fault"]["type"]) not in kept:
                kept.add((name, each["fault"]["type"]))
                print("STACK", name, wait, json.dumps(each), flush=True)
                print("RUN.ERR", got["err"][:6000], "END OF RUN.ERR", flush=True)
    say("SUMMARY")
    for name in arms:
        for wait in WAITS:
            print(name, wait, {kind: n for (a, w, kind), n in sorted(counts.items()) if (a, w) == (name, wait)}, flush=True)
    sys.exit(0)
