"""The items that need no plant, on the installed app of the head."""

import sys

from drive import GPU, RENDERER, closed_while_it_starts, finish, killed, no_runtime, normal_shape, run

command = [sys.argv[1]]
given = command, None
shape = run("the ordinary run, installed", normal_shape, "the ordinary run, installed", *given) or {}
run("item 3, installed", killed, "item 3, installed", *given, False, RENDERER)
run("item 4, and then native code in the renderer, installed", killed, "item 4, installed", *given, False, GPU)
run("item 7, installed", no_runtime, "item 7, installed", *given, False, shape, late=True)
for turn in range(5):
    run(f"item 8, installed, {turn + 1} of 5", closed_while_it_starts, "item 8, installed", *given)
finish()
