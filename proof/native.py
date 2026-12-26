"""Item 2 of the card, on Windows: one case per process, through open_child."""

import ctypes
import json
import os
import re
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

from ritmelli.diagnostics import calls
from ritmelli.ports.process.child import open_child
from ritmelli.reports.trace import Trace

PYTHON = sys._base_executable
SOURCE = Path("src/ritmelli/ports/analysis/child.py").read_text("utf-8").splitlines()
READS = "asked = json.loads(sys.stdin.readline())"
RAISES = "import faulthandler, sys; faulthandler.enable(); faulthandler._raise_exception(int(sys.argv[2], 16))"
RAISES_IN_A_THREAD = """
import faulthandler, sys, threading
faulthandler.enable()
code = int(sys.argv[2], 16)
second = threading.Thread(target=faulthandler._raise_exception, args=(code,))
second.start()
second.join()
"""
ABORTS = "import faulthandler; faulthandler.enable(); faulthandler._sigabrt()"
CATCHES = """
import ctypes, faulthandler, sys
faulthandler.enable()
try:
    ctypes.string_at(0)
except OSError:
    sys.exit(70)
"""
ALL_ACCESS = 0x1FFFFF
SNAP_THREADS = 0x4
CONTEXT_CONTROL = 0x100001
CONTEXT_SIZE, FLAGS_AT, RIP_AT = 1232, 0x30, 0xF8
NOWHERE = 0x10

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
for name in ("OpenThread", "OpenProcess", "CreateToolhelp32Snapshot", "CreateRemoteThread"):
    getattr(kernel, name).restype = wintypes.HANDLE

told: list = []
calls.record_with(told.append)


class ThreadEntry(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("thread", wintypes.DWORD), ("owner", wintypes.DWORD),
        ("base", wintypes.LONG), ("delta", wintypes.LONG), ("flags", wintypes.DWORD),
    ]


def must(done):
    if not done:
        raise ctypes.WinError(ctypes.get_last_error())
    return done


def times(call, handle):
    read = [wintypes.FILETIME() for _ in range(4)]
    must(call(wintypes.HANDLE(handle), *map(ctypes.byref, read)))
    return [each.dwHighDateTime << 32 | each.dwLowDateTime for each in read]


def main_thread(pid):
    """The first thread of the process, the one that runs its entry point."""
    snap = wintypes.HANDLE(kernel.CreateToolhelp32Snapshot(SNAP_THREADS, 0))
    entry, found = ThreadEntry(size=ctypes.sizeof(ThreadEntry)), []
    more = kernel.Thread32First(snap, ctypes.byref(entry))
    while more:
        if entry.owner == pid:
            handle = must(kernel.OpenThread(ALL_ACCESS, False, entry.thread))
            found.append((times(kernel.GetThreadTimes, handle)[0], entry.thread, handle))
        more = kernel.Thread32Next(snap, ctypes.byref(entry))
    print(f"threads of the child: {len(found)}")
    return min(found)[2]


def waits_for_work(pid):
    """It opened and then used no processor for 3 s. The line of the stack says what it waited for."""
    handle = must(kernel.OpenProcess(ALL_ACCESS, False, pid))
    began = still = time.monotonic()
    used = -1
    while time.monotonic() - still < 3:
        if time.monotonic() - began > 60:
            raise SystemExit("the child never stood still")
        _, _, inside, outside = times(kernel.GetProcessTimes, handle)
        if inside + outside != used:
            used, still = inside + outside, time.monotonic()
        time.sleep(0.2)
    print(f"the child stood still after {still - began:.1f} s, with {used / 1e7:.1f} s of processor")
    return handle


def in_the_main_thread(child):
    """The next instruction of the main thread becomes an address with no code. It runs once the read of stdin ends."""
    waits_for_work(child.pid)
    thread = wintypes.HANDLE(main_thread(child.pid))
    room = ctypes.create_string_buffer(CONTEXT_SIZE + 16)
    context = ctypes.addressof(room) + -ctypes.addressof(room) % 16
    ctypes.c_uint32.from_address(context + FLAGS_AT).value = CONTEXT_CONTROL
    if kernel.SuspendThread(thread) == -1:
        raise ctypes.WinError(ctypes.get_last_error())
    must(kernel.GetThreadContext(thread, ctypes.c_void_p(context)))
    ctypes.c_uint64.from_address(context + RIP_AT).value = NOWHERE
    must(kernel.SetThreadContext(thread, ctypes.c_void_p(context)))
    kernel.ResumeThread(thread)
    child.send("{}")


def in_a_thread_from_outside(child):
    handle = wintypes.HANDLE(waits_for_work(child.pid))
    must(kernel.CreateRemoteThread(handle, None, ctypes.c_size_t(0), ctypes.c_void_p(NOWHERE), None, 0, None))


def lived(argv, act=lambda _: None):
    said: list[str] = []
    before = set(threading.enumerate())
    child = open_child(argv, lambda _: None, said.append, None)
    followers = set(threading.enumerate()) - before
    act(child)
    for each in followers:
        each.join(45)
    assert not [each for each in followers if each.is_alive()], "a thread of the child is still there"
    print("stderr:", json.dumps(said))
    print("records:", [(each["kind"], each["process"], each["opens"], hex(numbers_of(each)["exit"])) for each in told])
    for each in told:
        print("record:", json.dumps(each))
    return said


def numbers_of(record):
    return (record["fault"] if record["kind"] == "fault" else record)["numbers"]


def two_records(code):
    """The child, which opens nothing, and then the fault in native, which opens the report."""
    ended, fault = told
    assert (ended["kind"], ended["opens"], fault["kind"], fault["opens"]) == ("child", False, "fault", True)
    assert (fault["where"], fault["fault"]["type"], ended["process"]) == ("native", "NativeCrash", fault["process"])
    assert numbers_of(ended)["exit"] == numbers_of(fault)["exit"]
    assert numbers_of(ended)["exit"] == code if code else numbers_of(ended)["exit"] != 0
    assert fault["fault"]["frames"]
    return fault


def no_folder(record):
    """No part of a folder of the runner, whole, and neither a backslash nor a drive."""
    text = json.dumps(record)
    folders = (Path.cwd(), Path(os.environ["TEMP"]), Path(sys.argv[2]).parent, Path.home())
    names = {part.lower() for each in folders for part in each.parts[1:]} - {"ritmelli"}
    names |= {os.environ[name].lower() for name in ("USERNAME", "COMPUTERNAME")}
    shown = set(re.split(r"[^\w.~-]+", text.lower()))
    assert "\\" not in text and not re.search(r"\b[A-Za-z]:/", text)
    assert not names & shown, names & shown
    print(f"no folder of the runner in the fault: none of {len(names)} names, no backslash and no drive")


def exe():
    lived([sys.argv[2], "--analyze"], in_the_main_thread)
    fault = two_records(0xC0000005)
    last = fault["fault"]["frames"][-1]
    print("last frame:", last, "->", SOURCE[last["line"] - 1].strip())
    assert (last["file"], last["function"], last["ours"]) == ("ports/analysis/child.py", "main", True)
    assert SOURCE[last["line"] - 1].strip() == READS
    no_folder(fault)
    trace = Trace.of(fault["fault"], fault["process"], True)
    print("Trace.of:", json.dumps(trace.fields), "left out:", trace.left_out)
    going = trace.fields["frames"][-1]
    assert trace.fields["type"] == "NativeCrash"
    assert (going["file"], going["line"]) == (last["file"], last["line"])


def exe_outside():
    lived([sys.argv[2], "--analyze"], in_a_thread_from_outside)
    assert [(each["kind"], each["opens"]) for each in told] == [("child", True)]


def second_thread():
    lived([PYTHON, "-c", RAISES_IN_A_THREAD, "--analyze", sys.argv[2]])
    two_records(int(sys.argv[2], 16))


def float_in_main():
    lived([PYTHON, "-c", RAISES, "--analyze", sys.argv[2]])
    two_records(3)


def abort():
    lived([PYTHON, "-c", ABORTS, "--analyze"])
    two_records(None)


def caught():
    said = lived([PYTHON, "-c", CATCHES, "--analyze"])
    assert any("Windows fatal exception: access violation" in line for line in said)
    [ended] = told
    assert (ended["kind"], ended["opens"], numbers_of(ended)["exit"]) == ("child", True, 70)


globals()[sys.argv[1]]()
print("OK")
