"""Item 5: three functions of sources/run.py, with a source whose process ends on any
request, or with one that only sleeps, as an exe that stays behind its window."""

import sys
import tempfile
import time
from pathlib import Path
from queue import Empty, SimpleQueue

from ritmelli.sources import children, run
from ritmelli.sources.effects import (
    DownloadAudio,
    DownloadFailed,
    Resolve,
    ResolveFailed,
    SearchFailed,
    SearchTracks,
)

sleeps = sys.argv[1] == "sleeps"
opened = []
open_child = children.open_child
wrong = []


def remembered(*args):
    opened.append(open_child(*args))
    return opened[-1]


def check(holds, what):
    print(f"  {'ok   ' if holds else 'WRONG'} {what}", flush=True)
    if not holds:
        wrong.append(what)


def told(function, effect, wait):
    events = SimpleQueue()
    began = time.monotonic()
    function(effect, lambda event: events.put((time.monotonic() - began, event)))
    try:
        seconds, event = events.get(timeout=wait)
    except Empty:
        print(f"  | {function.__name__}: nothing in {time.monotonic() - began:.1f} s")
        return time.monotonic() - began, None
    print(f"  | {function.__name__}: after {seconds:.1f} s, {event}")
    return seconds, event


children.open_child = remembered
if sleeps:
    children.argv = lambda _: [sys.executable, "-c", "import time; time.sleep(600)"]
print(f"  -- the process of the source {sys.argv[1]}")
folder = tempfile.TemporaryDirectory()
run.download_into(Path(folder.name))
search = SearchTracks("a song", 5, 0)
stream = Resolve("youtube:dQw4w9WgXcQ")
download = DownloadAudio("job", "youtube:dQw4w9WgXcQ")
try:
    seconds, event = told(run.search_tracks, search, 40)
    case = event.case if isinstance(event, SearchFailed) else None
    if sleeps:
        limit = float(run.SEARCH_TIMEOUT)
        check(case == "late" and limit <= seconds < limit + 3, f"search_tracks fails at its limit of {limit:g} s, with the case late")
    else:
        check(case == "quit" and seconds < 5, "search_tracks fails at once, with the case quit")
    seconds, event = told(run.resolve, stream, 40)
    failed = isinstance(event, ResolveFailed)
    if sleeps:
        limit = float(run.RESOLVE_TIMEOUT)
        check(failed and event.again is None and limit <= seconds < limit + 3, f"resolve fails at its limit of {limit:g} s, with no other attempt")
    else:
        check(failed and event.again is not None and event.again.attempt == 2 and seconds < 5, "resolve fails with another attempt in again")
    seconds, event = told(run.download_audio, download, 40)
    if sleeps:
        check(event is None and opened[-1].wait(0) is None, "download_audio tells nothing while the process sleeps")
    else:
        check(isinstance(event, DownloadFailed) and seconds < 5, "download_audio fails at once")
    if not sleeps:
        codes = [child.wait(5) for child in opened]
        check(codes == [70] * 3, f"the three processes ended with {codes}")
finally:
    for child in opened:
        child.kill()
        child.wait(5)
    time.sleep(0.5)
    folder.cleanup()
sys.exit(bool(wrong))
