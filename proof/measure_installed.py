"""The installed app of the head and the same one with the exe of the base, each copied over ritmelli.exe before its turn. Usage: measure_installed.py <the exe> early|late"""

import shutil
import sys
import time
from pathlib import Path

from drive import check, early_as_it_opens, finish, kill, left_open, run, say
from measure import clean, late, titles

exe = Path(sys.argv[1])
kept = Path(sys.argv[2])
held = {name: kept / f"{name}.exe" for name in ("head", "base")}
kept.mkdir()
shutil.copyfile(exe, held["head"])
shutil.copyfile(exe.parent / "_internal" / "base.bin", held["base"])
given = [str(exe)], None


def swap(name: str) -> None:
    for turn in range(80):
        try:
            shutil.copyfile(held[name], exe)
        except PermissionError:
            if turn == 40:
                left = left_open()
                say("LEFT OPEN 10 s after the last app closed:", left)
                for each in left:
                    kill(int(each.split()[0]), 1)
            time.sleep(0.25)
        else:
            return
    raise RuntimeError("the exe is still open")


# this one runs on two machines: early, the base goes first, and late, the head does
began, took, orders = time.monotonic(), [], [("head", "base")] * 3 + [("base", "head")] * 3
for turn, order in enumerate(orders if sys.argv[3] == "late" else orders[::-1]):
    for name in order:
        if time.monotonic() - began > 480:
            say("no time left for", name)
            continue
        swap(name)
        took.append((name, run(f"item 3, installed {name}, pair {turn + 1}, {' then '.join(order)}", late, f"installed {name}, pair {turn + 1}", *given)))
say("SUMMARY item 3, installed, in the order they ran:", [(name, each and round(each, 1)) for name, each in took])
check(f"12 runs of item 3, {len(took)}", len(took) == 12)
clean()
normal = run("item 1, installed, as the window opens", early_as_it_opens, given, given, swap)
titles(normal)
finish()
