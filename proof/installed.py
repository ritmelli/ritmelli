"""Item 7 on the installed app of the head, with a failure at once and with one that comes later."""

import sys

from drive import finish, no_runtime, normal_shape, run

command = [sys.argv[1]]
given = "installed app of the head", command, None
shape = run("the ordinary run, installed", normal_shape, *given) or {}
run("item 7, installed", no_runtime, *given, False, shape)
run("item 7, a failure that comes later, installed", no_runtime, *given, False, shape, late=True)
finish()
