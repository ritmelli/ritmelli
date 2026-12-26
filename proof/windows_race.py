"""Item 2 on Windows, beyond the card: 200 children that end by themselves with 0xC0000005, each
killed by whoever hears the end of its output."""

import sys
import threading
from collections import Counter
from queue import SimpleQueue

from ritmelli.diagnostics import calls
from ritmelli.ports.process.child import open_child

CRASHES = "import ctypes; ctypes.WinDLL('kernel32').TerminateProcess(ctypes.c_void_p(-1), ctypes.c_uint(0xC0000005))"
told, opened, alive = [], SimpleQueue(), 0
calls.record_with(told.append)


def heard(line):
    assert line is None
    opened.get(timeout=5).kill()


for _ in range(200):
    before = set(threading.enumerate())
    child = open_child([sys._base_executable, "-I", "-S", "-c", CRASHES, "--source"], heard, print, None)
    followers = set(threading.enumerate()) - before
    opened.put(child)
    for each in followers:
        each.join(8)
    alive += child.cause == "app"
exits = Counter(hex(each["numbers"]["exit"]) for each in told)
print(f"200 children ended with 0xC0000005; killed before their exit code was there: {alive}; records: {len(told)}; exits: {dict(exits)}; opens: {dict(Counter(each['opens'] for each in told))}")
sys.exit(exits != {"0xc0000005": 200})
