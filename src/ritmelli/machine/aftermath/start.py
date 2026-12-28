"""The thread that reads the aftermath: what a process left behind that the journal does
not hold. Each reader runs apart, so one that breaks keeps no other from its turn."""

import configparser
import contextlib
import importlib
import json
import pkgutil
import sys
from collections.abc import Callable
from fnmatch import fnmatchcase
from functools import partial
from pathlib import Path
from threading import Event, Thread

from ritmelli import diagnostics
from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json
from ritmelli.machine import aftermath
from ritmelli.machine.aftermath.readers import Opening, Retry, Stopped, lines, readers
from ritmelli.storage import disk

FILE = "aftermath.json"
PYTEST_INI = Path(__file__).parents[4] / "pytest.ini"
FIRST_S = Constant(20.0, "s", why="Until then the sound that starts has the PC.")
EVERY_S = Constant(600.0, "s", why="The app can stay open for days.")
STOP_S = Constant(
    1.0, "s", why="A read that hangs must not hold the app open once it is closed."
)


def _names() -> list[str]:
    """The files of this folder but the tests. The installed app carries no test, and no
    pytest.ini to name them."""
    pytest_ini = configparser.ConfigParser()
    pytest_ini.read(PYTEST_INI, encoding="utf-8")
    tests = pytest_ini.get("pytest", "python_files", fallback="").split()
    names = [each.name for each in pkgutil.iter_modules(aftermath.__path__)]
    return [n for n in names if not any(fnmatchcase(f"{n}.py", t) for t in tests)]


class Reading:
    """The file keeps the bookmark of each reader in a line of JSON of its own, so a
    line that a power cut damaged loses only that one. While the file cannot be read, no
    reader runs: with no bookmark it would tell twice or never. What breaks leaves
    one fault until it goes well again. At shutdown only a retry is safe to save:
    the journal may already be closed, so a reader must not advance past a record."""

    def __init__(self, file: Path, opening: Opening, /) -> None:
        self._file, self._opening = file, opening
        self._bookmarks = dict[str, Json]()
        self._loaded = False
        self._written: bytes | None = None
        self._broken = set[str]()

    def turn(self) -> None:
        if not self._loaded:
            self._apart("bookmarks", self._load)
        for name in readers if self._loaded else ():
            self._apart(name, partial(self._read, name))
            if self._opening.stopped.is_set():
                return

    def _apart(self, name: str, act: Callable[[], object], /) -> None:
        try:
            act()
        except Exception as error:
            if name not in self._broken:
                diagnostics.fault(error, f"aftermath.{name}")
            self._broken.add(name)
        else:
            self._broken.discard(name)

    def _load(self) -> None:
        for name in _names():
            module = f"{aftermath.__name__}.{name}"
            self._apart(name, partial(importlib.import_module, module))
        with contextlib.suppress(FileNotFoundError):
            for line in lines(self._file, self._opening.stopped):
                with contextlib.suppress(ValueError):
                    kept: Json = json.loads(line)
                    self._bookmarks |= kept if isinstance(kept, dict) else {}
        self._loaded = True

    def _read(self, name: str, /) -> None:
        kept = readers[name](self._opening, self._bookmarks.get(name))
        if isinstance(kept, Retry):
            self._keep(name, kept.bookmark)
            raise kept.error
        if not self._opening.stopped.is_set():
            self._keep(name, kept)

    def _keep(self, name: str, bookmark: Json) -> None:
        self._bookmarks[name] = bookmark
        self._apart("bookmarks", self._save)

    def _save(self) -> None:
        each = [json.dumps({name: kept}) for name, kept in self._bookmarks.items()]
        told = "".join(f"{line}\n" for line in each).encode()
        if told != self._written:
            disk.write_bytes(self._file, told)
            self._written = told


def _turns(stopped: Event, turn: Callable[[], None], /) -> None:
    wait = FIRST_S
    with contextlib.suppress(Stopped):
        while not stopped.wait(wait):
            turn()
            wait = EVERY_S


def start(data_folder: Path, /) -> Callable[[], None]:
    """Gives what stops it."""
    stopped = Event()
    logs = data_folder / "logs"
    opening = Opening(Path(sys.executable).parent, stopped, logs)
    reading = Reading(logs / FILE, opening)
    thread = Thread(
        target=_turns, args=(stopped, reading.turn), name="aftermath", daemon=True
    )
    thread.start()

    def stop() -> None:
        stopped.set()
        thread.join(STOP_S)

    return stop
