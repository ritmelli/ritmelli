import socket
import subprocess
import sys
import time

from ritmelli.machine import single_instance

LOCK = r"Local\Ritmelli-8799"
USE = "import time; from ritmelli.machine import single_instance as s; "
CLAIM = USE + f"print('a claim' if s.claim({LOCK!r}) is not None else None)"
HOLD = USE + f"h = s.claim({LOCK!r}); print(h is not None, flush=True); time.sleep(3)"


def third():
    ran = subprocess.run(
        [sys.executable, "-c", CLAIM], capture_output=True, text=True, check=True
    )
    return ran.stdout.strip()


before = third()
print("nobody holds the lock, a third process claims it:", before)
holder = subprocess.Popen(
    [sys.executable, "-c", HOLD], stdout=subprocess.PIPE, text=True
)
held = holder.stdout.readline().strip()
print("the first process took the lock:", held)
with socket.socket() as probe:
    closed = probe.connect_ex(("127.0.0.1", 8799)) != 0
print("port 8799 is closed:", closed)
alive = holder.poll() is None
print("the first process still holds it at the call:", alive)
start = time.monotonic()
given = single_instance.offer(8799, "saturday-0123456789abcdef", LOCK)
spent = time.monotonic() - start
print(f"offer gave {given} after {spent:.1f} s")
ended = holder.wait(timeout=10)
print("the first process ended with", ended)
after = third()
print("a third process claims the lock:", after)
assert (before, held, closed, alive) == ("a claim", "True", True, True)
assert given is None
assert spent < 20
assert (ended, after) == (0, "None")
print("ITEM 3 PASS")
