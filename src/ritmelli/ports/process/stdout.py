import os
import sys


def say(line: str) -> None:
    os.write(sys.stdout.fileno(), f"{line}\n".encode("ascii", "backslashreplace"))
