"""The installed app of the head and the same one with the exe of the base, each copied over ritmelli.exe before its turn. Usage: measure_installed.py <the exe> early|late"""

import shutil
import sys
import time
from pathlib import Path

from drive import finish, kept_maximized, kill, left_open, run, say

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


for saved in (False, True):
    for name in ("base", "head", "base", "head"):
        swap(name)
        run(f"installed {name}, {saved}", kept_maximized, f"installed {name}", *given, saved)
finish()
