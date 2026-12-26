"""The items that need no plant, on the installed app of the head."""

import sys

from drive import by_the_x, cancelled, ended, finish, run

command = [sys.argv[1]]
given = "installed app of the head", command, None
run("item 3, installed", ended, *given, False)
run("item 4, installed", cancelled, *given)
run("item 5, installed", by_the_x, *given)
finish()
