"""Item 4: the disk sleeps 2 s in the middle of a swap. stuck.py <folder>"""

import os
import sys
import threading
import time
from pathlib import Path

from ritmelli.kernel import Role
from ritmelli.kernel.command import Registry
from ritmelli.kernel.keeper_test import Boom, Set, kept, refuse
from ritmelli.transports.run_log import logged

MOST = 1 << 20
SLEEP = 2.0
PRINTS = 1000

logs = Path(sys.argv[1])
path = logs / "run.err"
asleep, awake = threading.Event(), threading.Event()
real_replace = Path.replace
wrong: list[str] = []


def say(text: str) -> None:
    os.write(1, f"{text}\n".encode())


def slow_replace(self: Path, target: Path) -> Path:
    if self.name == "run.err":
        asleep.set()
        time.sleep(SLEEP)
        awake.set()
    return real_replace(self, target)


logged(logs)
keeper = kept(Registry({"boom": Boom, "set": Set}, (), {}), "sound", refuse)
keeper.start()
for _ in range(MOST // 1024 - 1):
    print("y" * (1024 - 27), file=sys.stderr)
deadline = time.monotonic() + 20
while not path.exists() or path.stat().st_size < MOST - 1024:
    if time.monotonic() > deadline:
        say(f"ITEM 4 FAILS: run.err has {path.stat().st_size} bytes after 20 s")
        os._exit(1)
    time.sleep(0.01)
Path.replace = slow_replace
filled = threading.Thread(target=print, args=("z" * 2048,), kwargs={"file": sys.stderr})
filled.start()
if not asleep.wait(5):
    say("ITEM 4 FAILS: the line that fills the file started no swap")
    os._exit(1)

times: list[float] = []


def work() -> None:
    for number in range(PRINTS):
        begun = time.perf_counter()
        print(f"print {number}", file=sys.stderr)
        times.append(time.perf_counter() - begun)


printer = threading.Thread(target=work)
printer.start()
printer.join()
prints_in_time = not awake.is_set()
answers: list[tuple[str, float, str]] = []
for name, args in (("boom", {}), ("set", {"n": 1}), ("boom", {})):
    begun = time.perf_counter()
    reply = keeper.submit(name, args, Role.PC, "").result(10)
    took = time.perf_counter() - begun
    answers.append((name, took, reply.error.key if reply.error else "ok"))
commands_in_time = not awake.is_set()

worst = max(times) * 1000
say(
    f"{len(times)} prints, the slowest {worst:.3f} ms, all while the disk slept"
    f" {prints_in_time}; commands"
    f" {', '.join(f'{n} {t * 1000:.2f} ms ({said})' for n, t, said in answers)},"
    f" all while the disk slept {commands_in_time}"
)
if worst >= 1:
    late = sum(1 for each in times if each >= 0.001)
    wrong.append(f"{late} prints took 1 ms or more, the slowest {worst:.3f} ms")
if any(took >= 0.05 for _, took, _ in answers):
    wrong.append("a command took 50 ms or more to answer")
if [said for *_, said in answers] != ["kernel.defect", "ok", "kernel.defect"]:
    wrong.append(f"the commands answered {answers}")
if not prints_in_time or not commands_in_time:
    wrong.append("the disk woke up before the prints and the commands were over")
awake.wait(10)
sys.stderr.close()
time.sleep(0.5)
text = path.read_text("utf-8")
effects = text.count("An effect failed: Resolve: ")
printed = sum(f" print {number}\n" in text for number in range(PRINTS))
say(f"after the swap run.err has {printed} of the prints and {effects} failed effects")
if (printed, effects) != (PRINTS, 2):
    wrong.append("run.err lost what was printed while the disk slept")
for each in wrong:
    say(f"WRONG: {each}")
say("ITEM 4 FAILS" if wrong else "ITEM 4 PASSES")
os._exit(1 if wrong else 0)
