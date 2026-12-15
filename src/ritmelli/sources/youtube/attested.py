"""The visitor a YouTube player attested: Edge plays a video headless, and its player
sends /api/stats/atr for the VISITOR_DATA of the page. YouTube trusts it only with a
mouse and a user agent that does not say HeadlessChrome: Edge shows its user agent,
then plays with Chrome in place of HeadlessChrome. Every child shares it through one
file, since a child lives at most an hour. A thread attests, since a child answers one
request after the other; one a killed child left running starts again past TIMEOUT."""

import contextlib
import os
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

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

place = Path(tempfile.gettempdir()) / "ritmelli-youtube-visitor.json"
clock = time.time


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


def visitor() -> str | None:
    kept = _read()
    if isinstance(kept, disk.Unreadable):
        return None
    found, at, _ = kept
    return found if clock() - at < TRUST else None


def _sweep() -> None:
    for left in place.parent.glob(f"{FOLDER_PREFIX}*"):
        with contextlib.suppress(OSError):
            if clock() - left.stat().st_mtime > TIMEOUT:
                shutil.rmtree(left)


def attest(program: Path) -> None:
    _sweep()
    with tempfile.TemporaryDirectory(
        prefix=FOLDER_PREFIX, dir=place.parent, ignore_cleanup_errors=True
    ) as folder:
        log = Path(folder, "net.json")
        browser = [str(program), *HEADLESS, f"--user-data-dir={folder}"]
        try:
            shown = AGENT.search(run([*browser, SHOW_AGENT], TIMEOUT / 2)[1])
            agent = shown[0].replace("HeadlessChrome", "Chrome") if shown else ""
            argv = [
                *browser,
                "--mute-audio",
                "--autoplay-policy=no-user-gesture-required",
                f"--blink-settings={POINTER}",
                f"--user-agent={agent}",
                f"--log-net-log={log}",
                f"--virtual-time-budget={int(BUDGET)}",
                PAGE,
            ]
            page = run(argv, TIMEOUT / 2)[1] if agent else ""
        except OSError:
            page = ""
        found = VISITOR_DATA.search(page)
        played = log.is_file() and ATTESTATION in log.read_bytes()
        if found and played:
            _write(found.group(1), clock(), running=False)
        elif visitor() is None:
            _write(None, clock(), running=False)


def refresh() -> None:
    program = edge()
    kept = _read()
    if program is None or isinstance(kept, disk.Unreadable):
        return
    found, at, running = kept
    wait = TIMEOUT if running else TRUST if found is not None else RETRY
    if clock() - at < wait:
        return
    if _write(None, clock(), running=True):
        start(lambda: attest(program))


def forget(asked: str | None) -> None:
    kept = _read()
    if asked is not None and not isinstance(kept, disk.Unreadable) and asked == kept[0]:
        _write(None, 0.0, running=False)
