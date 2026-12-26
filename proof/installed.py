"""The items that need no plant, on the installed app of the head."""

import sys

from drive import NATIVE, by_the_x, cancelled, closed_while_it_starts, ended, finish, killed, no_runtime, normal_shape, run

command = [sys.argv[1]]
given = "installed app of the head", command, None
shape = run("the ordinary run, installed", normal_shape, *given) or {}
run("item 2, installed", killed, *given, False)
run("item 2, the graphics process and then native code, installed", killed, *given, False, NATIVE)
run("item 3, installed", ended, *given, False)
run("item 4, installed", cancelled, *given)
run("item 5, installed", by_the_x, *given)
run("item 7, installed", no_runtime, *given, False, shape, late=True)
for turn in range(5):
    run(f"item 8, installed, {turn + 1} of 5", closed_while_it_starts, *given)
finish()
