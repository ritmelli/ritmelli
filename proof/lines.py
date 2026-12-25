"""Item 2: four threads print numbered lines, each 200 bytes in the file. lines.py <folder> <lines> <swaps>"""

import os
import re
import sys
import threading
import time
from pathlib import Path

from ritmelli.transports.run_log import logged

STAMP = rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d"
MOST = 1 << 20
LINE = 200
THREADS = 4

logs, count, swaps = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
moves: list[str] = []


def heard(event: str, args: tuple[object, ...]) -> None:
    if event == "os.rename" and Path(str(args[0])).name == "run.err":
        moves.append(Path(str(args[1])).name)


def say(text: str) -> None:
    os.write(1, f"{text}\n".encode())


sys.addaudithook(heard)
logged(logs)
raised: list[BaseException] = []


def work(thread: int) -> None:
    for number in range(count // THREADS):
        text = f"{thread} {number:06d} "
        try:
            print(text.ljust(LINE - 26 - len(os.linesep), "x"), file=sys.stderr)
        except BaseException as error:
            raised.append(error)


begun = time.perf_counter()
workers = [threading.Thread(target=work, args=(n,)) for n in range(THREADS)]
for worker in workers:
    worker.start()
for worker in workers:
    worker.join()
printed = time.perf_counter() - begun
writers = [t for t in threading.enumerate() if t.name == "run-log"]
sys.stdout.close()
sys.stderr.close()
for writer in writers:
    writer.join(60)

end = os.linesep.encode()
wrong: list[str] = []
kept: list[tuple[int, int]] = []
stamps: set[bytes] = set()
for name in ("run.previous.err", "run.err"):
    path = logs / name
    data = path.read_bytes() if path.exists() else b""
    say(f"{name}: {len(data)} bytes, {data.count(end)} lines")
    if len(data) > MOST:
        wrong.append(f"{name} passes 1 MiB: {len(data)} bytes")
    if data and not data.endswith(end):
        wrong.append(f"{name} ends in a cut line")
    for line in data.split(end)[:-1]:
        found = re.fullmatch(rb"(%s) (\d) (\d{6}) x+" % STAMP, line)
        if found is None or len(line) + len(end) != LINE:
            wrong.append(f"{name} has a line that is not whole: {line[:60]!r}")
        else:
            stamps.add(found[1][-6:])
            kept.append((int(found[2]), int(found[3])))
missing = count - len(set(kept))
if len(kept) != len(set(kept)):
    wrong.append(f"{len(kept) - len(set(kept))} lines are there twice")
for thread in range(THREADS):
    numbers = [number for of, number in kept if of == thread]
    if numbers != list(range(count // THREADS - len(numbers), count // THREADS)):
        wrong.append(f"thread {thread} misses lines that are not its first ones")
expected = 0 if swaps == 1 else (swaps - 1) * (MOST // LINE)
if missing != expected:
    wrong.append(f"{missing} lines are missing, not {expected}")
if moves != ["run.previous.err"] * (swaps + 1):
    wrong.append(f"run.err was moved {len(moves)} times, not at the open and {swaps} times")
if raised:
    wrong.append(f"{len(raised)} prints raised, the first {raised[0]!r}")
say(
    f"{count} lines of {LINE} bytes from {THREADS} threads in {printed:.2f} s, moves asked"
    f" {len(moves)} (one is the open), missing {missing}, offsets"
    f" {sorted(s.decode() for s in stamps)}, prints that raised {len(raised)}"
)
for each in wrong[:8]:
    say(f"WRONG: {each}")
say("ITEM 2 FAILS" if wrong else "ITEM 2 PASSES")
os._exit(1 if wrong else 0)
