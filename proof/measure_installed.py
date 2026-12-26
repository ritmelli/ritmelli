"""The installed app of the head and the same one with the exe of the base, each copied over ritmelli.exe before its turn. Usage: measure_installed.py <the exe> early|late"""

import shutil
import sys
import time
from pathlib import Path

from drive import check, closed_while_it_starts, finish, no_runtime, normal_shape, run, say
from measure import clean, debugged, late, paired, titles

exe = Path(sys.argv[1])
kept = Path(sys.argv[2])
held = {name: kept / f"{name}.exe" for name in ("head", "base")}
kept.mkdir()
shutil.copyfile(exe, held["head"])
shutil.copyfile(exe.parent / "_internal" / "base.bin", held["base"])
given = [str(exe)], None


def swap(name: str) -> None:
    for turn in range(40):
        try:
            shutil.copyfile(held[name], exe)
        except PermissionError:
            time.sleep(0.25)
        else:
            return
    raise RuntimeError("the exe is still open")


if sys.argv[3] == "early":
    swap("head")
    shape = run("the ordinary run, installed head", normal_shape, "installed head", *given) or {}
    run("item 1, installed head", no_runtime, "installed head", *given, False, shape)
    swap("base")
    run("item 1, installed base", no_runtime, "installed base", *given, True, shape, unheard=True)
    with debugged():
        paired(given, given, 10, swap)
    swap("head")
    for turn in range(5):
        run(f"item 4, installed head, {turn + 1} of 5", closed_while_it_starts, "item 4, installed head", *given)
else:
    began, took = time.monotonic(), []
    for turn, order in enumerate([("head", "base")] * 3 + [("base", "head")] * 3):
        for name in order:
            if time.monotonic() - began > 480:
                say("no time left for", name)
                continue
            swap(name)
            took.append((name, run(f"item 3, installed {name}, pair {turn + 1}, {' then '.join(order)}", late, f"installed {name}, pair {turn + 1}", *given)))
    say("SUMMARY item 3, installed, in the order they ran:", [(name, each and round(each, 1)) for name, each in took])
    check(f"12 runs of item 3, {len(took)}", len(took) == 12)
    clean()
    swap("head")
    titles(run("the ordinary run, installed head", normal_shape, "installed head", *given))
finish()
