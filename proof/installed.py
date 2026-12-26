"""The items that need no plant, on the installed app of the head."""

import sys

from drive import NATIVE, by_the_x, cancelled, closed_while_it_starts, ended, finish, killed, no_runtime, normal_shape, run

command = [sys.argv[1]]
given = "installed app of the head", command, None
shape = run("the ordinary run, installed", normal_shape, *given) or {}
for turn in range(5):
    run(f"3, installed, {turn + 1} of 5", closed_while_it_starts, *given)
run("4, installed", no_runtime, *given, False, shape, late=True)
run("5, the end of the session, installed", ended, *given, False)
run("5, the X of Windows, installed", by_the_x, *given)
run("card 2, installed", killed, *given, False)
run("card 2, the graphics process and then native code, installed", killed, *given, False, NATIVE)
run("card 4, installed", cancelled, *given)
finish()
