"""The visitor a YouTube player attested: Edge plays a video headless, and its player
sends /api/stats/atr for the VISITOR_DATA of the page. YouTube trusts it only with a
mouse and a user agent that does not say HeadlessChrome: Edge shows its user agent,
then plays with Chrome in place of HeadlessChrome. Every child shares it through one
file, since a child lives at most an hour, with the moment of the last refusal of the
fast stream: it is of a visitor, so a new one ends it. A thread attests, since a child
answers one request after the other; one a killed child left running starts again past
TIMEOUT. Each one that ends tells how, and a child that can start none, with no Edge or
no use of the file, tells that once."""

import contextlib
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
BUDGET = Constant(20000, "ms", why="Edge attested within it on the owner's PC.")
TIMEOUT = Constant(60, "s", why="The slowest attestation took 6.4 s on the owner's PC.")
TRUST = Constant(2400, "s", why="An attested visitor still passed 54 min later.")
RETRY = Constant(600, "s", why="Where the attestation fails, Edge runs once in it.")
REFUSAL = Constant(3600, "s", why="The life of a child, which kept it until it ended.")

place = Path(tempfile.gettempdir()) / "ritmelli-youtube-visitor.json"
clock = time.time
told: set[str] = set()
refused_here = -math.inf


def start(work: Callable[[], None]) -> None:
    threading.Thread(target=work).start()


def _read() -> tuple[str | None, float, bool, float] | disk.Unreadable:
    match disk.read(place):
        case disk.Unreadable() as held:
            return held
        case {
            "visitor": str() | None as found,
            "at": float() as at,
            "running": bool() as running,
            **others,
        }:
            refused = others.get("refused")
            return found, at, running, refused if isinstance(refused, float) else 0.0
        case _:
            return None, 0.0, False, 0.0


def _write(found: str | None, at: float, running: bool, refused: float) -> bool:
    try:
        disk.write(
            place,
            {"visitor": found, "at": at, "running": running, "refused": refused},
        )
    except OSError:
        return False
    return True


def edge() -> Path | None:
    roots = (os.environ.get(name) for name in PROGRAM_FOLDERS)
    programs = (Path(root) / EDGE for root in roots if root)
    return next((program for program in programs if program.is_file()), None)


def visitor() -> str | None:
    kept = _read()
    if isinstance(kept, disk.Unreadable):
        return None
    found, at, *_ = kept
    return found if clock() - at < TRUST else None


def refusal_stands() -> bool:
    """While the file cannot be read, a child knows only the refusal it met."""
    kept = _read()
    if isinstance(kept, disk.Unreadable):
        return clock() - refused_here < REFUSAL
    found, _, _, refused = kept
    return found is None and clock() - refused < REFUSAL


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
        kept = _read()
        refused = 0.0 if isinstance(kept, disk.Unreadable) else kept[3]
        if found is not None:
            if not _write(found, clock(), running=False, refused=refused):
                code = "youtube.attest_file_held"
        elif visitor() is None:
            _write(None, clock(), running=False, refused=refused)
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
        found, at, running, refused = kept
        wait = TIMEOUT if running else TRUST if found is not None else RETRY
        if clock() - at < wait:
            return
        still = 0.0 if found is not None else refused
        if _write(None, clock(), running=True, refused=still):
            start(lambda: attest(program))
            return
    _tell_once("youtube.attest_file_held")


def forget(asked: str | None) -> bool:
    """Drops a visitor YouTube refused and keeps the moment, or nothing when a newer one
    came. False says that the file does not know of the refusal. After it drops one, the
    next attestation starts at once, but waits RETRY when the visitor lasted less than
    that and came less than REFUSAL after another refusal: where YouTube refuses each
    one, Edge runs once in RETRY."""
    global refused_here
    refused_here = now = clock()
    kept = _read()
    if asked is None or isinstance(kept, disk.Unreadable):
        return False
    found, at, running, refused = kept
    if found not in (None, asked) and now - at < TRUST:
        return True
    if found is not None:
        again = at - refused < REFUSAL and now - at < RETRY
        at = now if again else 0.0
    return _write(None, at, running, refused=now)
