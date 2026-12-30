"""The visitor a YouTube player attested: Edge plays a video headless, and its player
sends /api/stats/atr for the VISITOR_DATA of the page. YouTube trusts it only with a
mouse and a user agent that does not say HeadlessChrome: Edge shows its user agent,
then plays with Chrome in place of HeadlessChrome. Every child shares it through one
file, since a child lives at most an hour. A thread attests, since a child answers one
request after the other; one a killed child left running starts again past TIMEOUT.
Each one that ends tells how, and a child that can start none, with no Edge or no use
of the file, tells that once. A "not a bot" puts the fast stream last in every child
until Edge attests a new visitor, or for HOLD. A refusal is an empty file, dated by it:
each visitor that Edge attested has its own and, at any date, is not sent again. Those
of YouTube Music share one."""

import contextlib
import hashlib
import math
import os
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import LiteralString

from ritmelli import diagnostics
from ritmelli.kernel import Constant
from ritmelli.ports.process.run import run
from ritmelli.storage import disk

PAGE = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
SHOW_AGENT = "data:text/html,<script>document.write(navigator.userAgent)</script>"
AGENT = re.compile(r"Mozilla/5\.0 [^<]+")
POINTER = "primaryHoverType=2,availableHoverTypes=2,primaryPointerType=4,availablePointerTypes=4"
VISITOR_DATA = re.compile(r'"VISITOR_DATA":"([^"]+)"')
ATTESTATION = b"/api/stats/atr"
EDGE = Path("Microsoft", "Edge", "Application", "msedge.exe")
HEADLESS = ("--headless=new", "--no-first-run", "--dump-dom")
PROGRAM_FOLDERS = ("ProgramFiles(x86)", "ProgramFiles")
FOLDER_PREFIX = "ritmelli-edge-"
REFUSED = "ritmelli-youtube-refused"
BUDGET = Constant(20000, "ms", why="Edge attested within it on the owner's PC.")
TIMEOUT = Constant(60, "s", why="The slowest attestation took 6.4 s on the owner's PC.")
TRUST = Constant(2400, "s", why="An attested visitor still passed 54 min later.")
RETRY = Constant(600, "s", why="With no visitor YouTube takes, Edge runs once in it.")
HOLD = Constant(3600, "s", why="With no Edge, only time puts the fast stream first.")

place = Path(tempfile.gettempdir()) / "ritmelli-youtube-visitor.json"
clock = time.time
told: set[str] = set()


def start(work: Callable[[], None]) -> None:
    threading.Thread(target=work).start()


def _read() -> tuple[str | None, float, bool] | disk.Unreadable:
    match disk.read(place):
        case disk.Unreadable() as held:
            return held
        case {
            "visitor": str() | None as found,
            "at": float() as at,
            "running": bool() as running,
        }:
            return found, at, running
        case _:
            return None, 0.0, False


def _write(found: str | None, at: float, running: bool) -> bool:
    try:
        disk.write(place, {"visitor": found, "at": at, "running": running})
    except OSError:
        return False
    return True


def edge() -> Path | None:
    roots = (os.environ.get(name) for name in PROGRAM_FOLDERS)
    programs = (Path(root) / EDGE for root in roots if root)
    return next((program for program in programs if program.is_file()), None)


def _refusal(asked: str | None) -> Path:
    """Each child gets another visitor of YouTube Music: they share the file of None."""
    name = "music" if asked is None else hashlib.sha256(asked.encode()).hexdigest()
    return place.with_name(REFUSED) / name


def _refusals() -> list[Path]:
    with contextlib.suppress(OSError):
        return list(place.with_name(REFUSED).iterdir())
    return []


def _holds(refusal: Path, most: float = math.inf) -> bool:
    """One that is there and cannot be read holds: a song still asks both streams."""
    try:
        return abs(clock() - refusal.stat().st_mtime) < most
    except OSError as error:
        return not isinstance(error, FileNotFoundError)


def visitor() -> str | None:
    kept = _read()
    if isinstance(kept, disk.Unreadable):
        return None
    found, at, _ = kept
    if not clock() - at < TRUST or _holds(_refusal(found)):
        return None
    return found if _read() == kept else visitor()


def refused() -> bool:
    return any(_holds(each, HOLD) for each in _refusals()) and visitor() is None


def refuse(asked: str | None, trusted: bool) -> bool:
    """Whether every child sees it, or saw it until a new visitor ended it."""
    refusal, now = _refusal(asked if trusted else None), clock()
    try:
        refusal.parent.mkdir(exist_ok=True)
        refusal.touch()
        with contextlib.suppress(FileNotFoundError):
            os.utime(refusal, (now, now))
    except OSError:
        return False
    return True


def _sweep() -> None:
    with contextlib.suppress(OSError):
        for left in place.parent.glob(f"{FOLDER_PREFIX}*"):
            with contextlib.suppress(OSError):
                if clock() - left.stat().st_mtime > TIMEOUT:
                    shutil.rmtree(left)


def _play(program: Path, folder: str) -> tuple[str | None, LiteralString]:
    """The visitor, only when the player attested it, and the code of how it ended."""
    log = Path(folder, "net.json")
    browser = [str(program), *HEADLESS, f"--user-data-dir={folder}"]
    shown = AGENT.search(run([*browser, SHOW_AGENT], TIMEOUT / 2)[1])
    if shown is None:
        return None, "youtube.attest_no_agent"
    argv = [
        *browser,
        "--mute-audio",
        "--autoplay-policy=no-user-gesture-required",
        f"--blink-settings={POINTER}",
        f"--user-agent={shown[0].replace('HeadlessChrome', 'Chrome')}",
        f"--log-net-log={log}",
        f"--virtual-time-budget={int(BUDGET)}",
        PAGE,
    ]
    found = VISITOR_DATA.search(run(argv, TIMEOUT / 2)[1])
    if found is None:
        return None, "youtube.attest_no_visitor"
    if ATTESTATION not in log.read_bytes():
        return None, "youtube.attest_not_played"
    return found[1], "youtube.attested"


def attest(program: Path) -> None:
    _sweep()
    began = time.monotonic()
    with contextlib.ExitStack() as folders:
        try:
            made = tempfile.TemporaryDirectory(
                prefix=FOLDER_PREFIX, dir=place.parent, ignore_cleanup_errors=True
            )
            folder = folders.enter_context(made)
            found, code = _play(program, folder)
        except TimeoutError:
            found, code = None, "youtube.attest_late"
        except OSError:
            found, code = None, "youtube.attest_not_run"
        if found is not None:
            ended = _refusals()
            if _write(found, clock(), running=False):
                for refusal in ended:
                    with contextlib.suppress(OSError):
                        refusal.unlink()
            else:
                code = "youtube.attest_file_held"
        elif visitor() is None:
            _write(None, clock(), running=False)
        diagnostics.reason(code, took_seconds=time.monotonic() - began)


def _tell_once(code: LiteralString) -> None:
    if code not in told:
        told.add(code)
        diagnostics.reason(code)


def refresh() -> None:
    program = edge()
    if program is None:
        _tell_once("youtube.attest_no_edge")
        return
    kept = _read()
    if not isinstance(kept, disk.Unreadable):
        found, at, running = kept
        lasting = found is not None and _refusal(found) not in _refusals()
        wait = TIMEOUT if running else TRUST if lasting else RETRY
        if clock() - at < wait:
            return
        if _write(None, clock(), running=True):
            start(lambda: attest(program))
            return
    _tell_once("youtube.attest_file_held")
