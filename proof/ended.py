"""Item 5: an error ends the app while each opening of a file takes 0.3 s more. ended.py [<folder>]"""

import sys
import time
from pathlib import Path
from typing import Any

from ritmelli.transports.run_log import logged

real_open: Any = Path.open


def slow_open(self: Path, *given: Any, **options: Any) -> Any:
    time.sleep(0.3)
    return real_open(self, *given, **options)


def inner() -> None:
    raise ValueError("the cause")


def outer() -> None:
    try:
        inner()
    except ValueError as cause:
        raise RuntimeError("the end of the app") from cause


Path.open = slow_open
if len(sys.argv) > 1:
    logged(Path(sys.argv[1]))
outer()
