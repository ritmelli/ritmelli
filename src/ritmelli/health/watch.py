"""The thread that runs the health rules while the app is open. It reads the state and
the meter, takes each deck end and each handover, and changes nothing in the app. It
loads the rules too: when one does not load, none runs and a fault says so, but the
app still opens."""

import configparser
import importlib
import pkgutil
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from fnmatch import fnmatchcase
from pathlib import Path
from threading import Event, Thread

from ritmelli import diagnostics
from ritmelli.audio.core.meters import Meter
from ritmelli.health import ends
from ritmelli.health import rules as folder
from ritmelli.health.episode import LOOK_S, Episode
from ritmelli.health.rule import Look, Rule, rules
from ritmelli.kernel import Constant
from ritmelli.kernel.keeper import Snapshot

PYTEST_INI = Path(__file__).parents[3] / "pytest.ini"
STOP_S = Constant(
    1.0, "s", why="A rule that hangs must not hold the app open once it is closed."
)


def shipped() -> list[Rule]:
    """Loads each rule of the folder, and none of the tests next to them. The installed
    app carries no test, and no pytest.ini."""
    pytest_ini = configparser.ConfigParser()
    pytest_ini.read(PYTEST_INI)
    tests = pytest_ini.get("pytest", "python_files", fallback="").split()
    for each in pkgutil.iter_modules(folder.__path__):
        if not any(fnmatchcase(f"{each.name}.py", test) for test in tests):
            importlib.import_module(f"{folder.__name__}.{each.name}")
    return rules


class Watch:
    """Shows each look to every rule, next to the look before it. The first look is its
    own look before. A rule that raises leaves one fault and is not run again."""

    def __init__(self, found: Iterable[Rule], /) -> None:
        counted = defaultdict[str, list[object]](list)
        self._episodes = [
            Episode(each, counted[each.check.__module__]) for each in found
        ]
        self._before: Look | None = None

    def see(self, now: Look, /) -> None:
        before, self._before = self._before or now, now
        for each in tuple(self._episodes):
            try:
                each.see(now, before)
            except Exception as error:
                self._episodes.remove(each)
                diagnostics.fault(error, "health")


def start(
    snapshot: Callable[[], Snapshot],
    meter: Callable[[], Meter | None],
    data_folder: Path,
    /,
) -> Callable[[], None]:
    """Gives what stops it. While the sound has no meter yet, there is no look."""
    stopped = Event()

    def watch() -> None:
        found = shipped()
        diagnostics.health("health.watching", opens=False, rules=len(found))
        seen = Watch(found)
        while True:
            if (heard := meter()) is not None:
                at, state, end = time.monotonic(), snapshot().state, ends.taken()
                seen.see(Look(at, state, heard, data_folder, end))
            if stopped.wait(LOOK_S):
                return

    thread = Thread(target=watch, name="health", daemon=True)
    thread.start()

    def stop() -> None:
        stopped.set()
        thread.join(STOP_S)

    return stop
