"""Item 3: another process holds run.err so that it cannot move, and the app prints 3 MB. held.py <folder>"""

import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from ritmelli.transports.run_log import logged

STAMP = rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d"
CEILING = (1 << 20) + (1 << 18)
LINE = 200
COUNT = 15000

logs = Path(sys.argv[1])
path, aside = logs / "run.err", logs / "run.previous.err"
wrong: list[str] = []
raised: list[BaseException] = []
moves: list[float] = []


def heard(event: str, args: tuple[object, ...]) -> None:
    if event == "os.rename" and Path(str(args[0])).name == "run.err":
        moves.append(time.monotonic())


def say(text: str) -> None:
    os.write(1, f"{text}\n".encode())


def tell(number: int) -> None:
    try:
        print(
            f"{number:06d} ".ljust(LINE - 26 - len(os.linesep), "x"), file=sys.stderr
        )
    except BaseException as error:
        raised.append(error)


def settled() -> int:
    size, since = path.stat().st_size, time.monotonic()
    while time.monotonic() - since < 2:
        time.sleep(0.1)
        if (now := path.stat().st_size) != size:
            size, since = now, time.monotonic()
    return size


def whole(file: Path) -> list[int]:
    data = file.read_bytes()
    lines = data.split(os.linesep.encode())
    if lines.pop():
        wrong.append(f"{file.name} ends in a cut line")
    found = [re.fullmatch(STAMP + rb" (\d{6}) x+", line) for line in lines]
    if None in found:
        wrong.append(f"{file.name} has a line that is not whole")
    return [int(each[1]) for each in found if each is not None]


sys.addaudithook(heard)
logged(logs)
tell(0)
while not path.exists() or not path.stat().st_size:
    time.sleep(0.05)
holder = subprocess.Popen(
    [
        "powershell",
        "-NoProfile",
        "-Command",
        f"$f = [IO.File]::Open('{path.resolve()}', 'Open', 'Read', 'ReadWrite');"
        " [Console]::Out.WriteLine('held'); [Console]::Out.Flush();"
        " $null = [Console]::In.ReadLine(); $f.Close()",
    ],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
)
assert holder.stdin and holder.stdout
assert holder.stdout.readline().strip() == "held"
opened = len(moves)
for number in range(1, COUNT):
    tell(number)
held = settled()
asked = len(moves) - opened
say(
    f"held by pid {holder.pid}: {COUNT * LINE} bytes printed, run.err stopped at {held}"
    f" bytes ({held / (1 << 20):.4f} MiB), moves refused {asked},"
    f" run.previous.err there {aside.exists()}, prints that raised {len(raised)}"
)
if not CEILING - LINE < held <= CEILING:
    wrong.append(f"run.err stopped at {held} bytes, not within a line of {CEILING}")
if aside.exists():
    wrong.append("run.err went aside while it was held")
holder.stdin.write("\n")
holder.stdin.flush()
holder.wait(30)
free, number = time.monotonic(), COUNT
while not aside.exists() and time.monotonic() - free < 75:
    tell(number)
    number += 1
    time.sleep(0.5)
took = time.monotonic() - free
settled()
if not aside.exists():
    wrong.append(f"run.err did not go aside in {took:.1f} s after it was let go")
elif took > 61:
    wrong.append(f"run.err went aside {took:.1f} s after it was let go, not within 61 s")
else:
    before, after = whole(aside), whole(path)
    say(
        f"let go: aside after {took:.1f} s; run.previous.err {aside.stat().st_size} bytes,"
        f" lines {before[0]} to {before[-1]}; run.err lines {after[0]} to {after[-1]}"
    )
    if before != list(range(len(before))) or after != list(range(after[0], number)):
        wrong.append("the lines of the two files are not in their order")
if raised:
    wrong.append(f"{len(raised)} prints raised, the first {raised[0]!r}")
alive = [t.name for t in threading.enumerate()].count("run-log")
if alive != 2:
    wrong.append(f"{alive} run-log threads are alive, not 2")
for each in wrong:
    say(f"WRONG: {each}")
say("ITEM 3 FAILS" if wrong else "ITEM 3 PASSES")
os._exit(1 if wrong else 0)
