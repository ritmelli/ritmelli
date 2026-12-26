import importlib.util
import socket
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from ritmelli.machine import single_instance as head

LOCK = r"Local\Ritmelli-8799"
USE = "import sys; from ritmelli.machine import single_instance as s; "
CLAIM = USE + f"print('a claim' if s.claim({LOCK!r}) is not None else None)"
HOLD = USE + (
    f"h = s.claim({LOCK!r}); print(h is not None, flush=True); sys.stdin.readline()"
)


def at_40a555f():
    path = Path(__file__).with_name("single_instance_40a555f.py")
    spec = importlib.util.spec_from_file_location("single_instance_40a555f", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def third():
    ran = subprocess.run(
        [sys.executable, "-c", CLAIM], capture_output=True, text=True, check=True
    )
    return ran.stdout.strip()


which = sys.argv[1]
module = {"head": lambda: head, "40a555f": at_40a555f}[which]()
print("offer of", which, "from", Path(module.__file__).name)
before = third()
print("nobody holds the lock, a third process claims it:", before)
holder = subprocess.Popen(
    [sys.executable, "-c", HOLD],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
)
held = holder.stdout.readline().strip()
print("the first process took the lock:", held)
with socket.socket() as probe:
    closed = probe.connect_ex(("127.0.0.1", 8799)) != 0
print("port 8799 is closed:", closed)

read, waits, looks, told = [], [], [], []


def monotonic():
    read.append(time.monotonic())
    return read[-1]


def let_go(when):
    alive = holder.poll() is None
    holder.communicate("end\n", timeout=10)
    told.append((when, alive, holder.returncode, time.monotonic() - read[0]))


def sleep(seconds):
    end = read[0] + module.LINK_WAIT
    began = time.monotonic()
    waits.append((began - read[0], seconds))
    if not told and (seconds < module.STEP or began + seconds >= end):
        let_go("before the sleep of the wait that ends at the limit")
    time.sleep(seconds)
    if not told and time.monotonic() >= end:
        let_go("after that sleep, still inside the wait, which passed the limit")


real_claim = module.claim


def claim(name, /):
    got = real_claim(name)
    looks.append((time.monotonic() - read[0], got is not None))
    return got


module.time = SimpleNamespace(monotonic=monotonic, sleep=sleep)
module.claim = claim
given = module.offer(8799, "saturday-0123456789abcdef", LOCK)
spent = time.monotonic() - read[0]
print("waits, as (start, length):", [(round(a, 2), round(b, 3)) for a, b in waits])
print("looks at the lock, as (time, taken):", [(round(a, 2), b) for a, b in looks])
for when, alive, code, at in told:
    print(f"told the first process to end {when}: alive {alive}, exit {code}, {at:.2f} s")
print("sends:", len(waits))
print(f"offer gave {given} after {spent:.2f} s")
after = third()
print("a third process claims the lock:", after)
assert (before, held, closed) == ("a claim", "True", True)
assert len(told) == 1 and told[0][1:3] == (True, 0)
assert waits[-1][0] <= told[0][3], "the lock went free in the last wait"
assert not any(taken for _, taken in looks[: len(waits)]), "it was held at each look"
if which == "head":
    assert given is None and looks[len(waits) :] != [] and looks[-1][1]
    assert after == "None"
else:
    assert given is True and len(looks) == len(waits)
    assert after == "a claim"
print("ITEM 3 LAST WAIT", which, "AS THE CARD SAYS")
