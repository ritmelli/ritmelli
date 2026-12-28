"""Keep the upcoming autoplay track off the shelf. A transition and the deck
can ask for the same audio while it is still being prepared."""

import contextlib
import stat
import sys
from collections import OrderedDict
from collections.abc import Callable, Mapping
from concurrent.futures import Future, wait
from dataclasses import dataclass
from math import inf
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Any

from ritmelli import diagnostics
from ritmelli.audio import growing as files
from ritmelli.audio.growing import Growing
from ritmelli.features.queue.ops.video_id import VIDEO
from ritmelli.kernel import Constant
from ritmelli.ports.ffmpeg.tuning import FREEZE_S
from ritmelli.sources import children
from ritmelli.sources.effects import PrepareAudio, Resolve, Resolved

KEEP = Constant(3, "tracks", why="The outgoing track, the incoming one and the next.")
TRANSFERS = Constant(4, "children", why="One replacement while three files download.")
WAIT = Constant(11, "s", why="Leave time to ask for a stream within the deck deadline.")
PREPARE = Constant(30, "s", why="A transition can wait longer while the deck plays.")
RECHECK = Constant(
    0.25, "s", why="See soon that the queue or the deck changed during a download."
)
SEEK = Constant(
    2, "s", why="A seek closes the file for 0.05 s. The old decoder has EXIT_S to end."
)
HANDLED = (OSError, KeyError, TypeError, children.SourceFailed)


class Life:
    """A recent reader and fresh bytes can extend the initial deadline."""

    def __init__(self, seconds: float, ready: Future[Growing | None]) -> None:
        self.piece = children.clock()
        self._limit = self.piece + seconds
        self._ready = ready

    def left(self) -> float:
        now = children.clock()
        stream = self._ready.result() if self._ready.done() else None
        read = stream.last_read if stream is not None else -inf
        needed = min(read + SEEK, self.piece + FREEZE_S)
        return min(max(self._limit, needed) - now, RECHECK)


@dataclass
class Pending:
    folder: TemporaryDirectory[str]
    answer: Future[Mapping[str, Any] | children.SourceFailed]
    ready: Future[Growing | None]
    file: Future[files.Temporary]
    served: bool = False
    can_stream: bool = True
    deck_deadline: float | None = None

    def completed(self, path: Path) -> files.Temporary:
        with lock:
            if not self.file.done():
                file = files.Temporary(path)
                file.partial = self.ready.result()
                self.file.set_result(file)
            return self.file.result()

    def discard(self) -> None:
        if stream := self.ready.result():
            stream.discard(self.folder.cleanup)
        else:
            self.folder.cleanup()


kept: OrderedDict[str, Pending] = OrderedDict()
evicted: dict[str, Pending] = {}
lock = Lock()


def _release(cache: dict[str, Pending], ref: str, old: Pending) -> None:
    with lock:
        if cache.get(ref) is old:
            cache.pop(ref).discard()


def _said(target: str, error: Exception) -> None:
    print(f"autoplay: {type(error).__name__} preparing {target}", file=sys.stderr)


def _report(target: str, error: Exception) -> None:
    _said(target, error)
    match error:
        case children.NotRequested():
            return
        case children.SourceFailed():
            how = children.how(error)
        case TimeoutError():
            how = "late"
        case OSError():
            how = "not_started" if hasattr(error, "__notes__") else "disk"
        case _:
            how = "malformed"
    diagnostics.reason(f"standby.{how}")


def _download(target: str, timeout: float) -> Pending | None:
    active = (*kept.values(), *evicted.values())
    if sum(not p.answer.done() for p in active) >= TRANSFERS:
        return None
    return _launch(target, timeout)


def _launch(target: str, timeout: float) -> Pending:
    folder = TemporaryDirectory(prefix="ritmelli-next-", ignore_cleanup_errors=True)
    pending = Pending(folder, Future(), Future(), Future())
    life = Life(timeout, pending.ready)
    file = Path(folder.name) / f"{target}.webm" if VIDEO.fullmatch(target) else None
    request = {
        "op": "download",
        "target": target,
        "folder": folder.name,
        "temporary": file is not None,
    }

    def progress(_part: float) -> None:
        if not pending.ready.done() and file is not None:
            with contextlib.suppress(OSError):
                info = file.stat()
                if stat.S_ISREG(info.st_mode) and info.st_size:
                    pending.ready.set_result(Growing(str(file)))
        if pending.ready.done() and (stream := pending.ready.result()) is not None:
            life.piece = children.clock()
            stream.notify()

    def finish(answer: Mapping[str, Any] | children.SourceFailed) -> None:
        if not pending.ready.done():
            pending.ready.set_result(None)
        elif (stream := pending.ready.result()) is not None:
            match answer:
                case {"file": name, "hit": {"ref": ref}}:
                    stream.notify(
                        name == Path(stream).name and ref == f"youtube:{target}"
                    )
                case _:
                    stream.notify(False)
        pending.answer.set_result(answer)

    try:
        children.once("youtube", request, life.left, progress, finish)
    except OSError as error:
        folder.cleanup()
        error.add_note("the child did not start")
        raise
    return pending


def _discard_broken(ref: str) -> bool:
    cache = kept if ref in kept else evicted
    saved = cache.get(ref)
    if saved and saved.answer.done():
        file = saved.file.result() if saved.file.done() else None
        if any(item and item.failed for item in (file, saved.ready.result())):
            cache.pop(ref).discard()
            return True
    return False


def _pending(
    effect: Resolve,
    target: str,
    timeout: float,
    retrying: bool,
    wanted: Callable[[], bool | None],
) -> Pending | None:
    with lock:
        if wanted() is False:
            return None
        if retrying:
            previous = kept.get(effect.ref)
            return previous if previous and not previous.served else None
        if effect.on_air in kept:
            kept.move_to_end(effect.on_air)
        if effect.stream_error is not None:
            return kept.get(effect.ref)
        if _discard_broken(effect.ref) and wanted() is False:
            return None
        saved = kept.pop(effect.ref, None) or evicted.pop(effect.ref, None)
        pending = saved or _download(target, timeout)
        if pending is None:
            return None
        if saved and effect.lane == "deck.load":
            pending = Pending(saved.folder, saved.answer, saved.ready, saved.file)
        kept[effect.ref] = pending
        if len(kept) <= KEEP:
            return pending
        ref, old = kept.popitem(last=False)
        evicted[ref] = old
    old.answer.add_done_callback(lambda _: _release(evicted, ref, old))
    return pending


def prepare(effect: PrepareAudio, wanted: Callable[[], bool]) -> None:
    request = Resolve(effect.ref, on_air=effect.on_air)
    target = effect.ref.removeprefix("youtube:")
    try:
        pending = _pending(request, target, PREPARE, False, wanted)
    except OSError as error:
        _report(target, error)
        return
    if pending is None:
        return

    def finished(answer: Future[Mapping[str, Any] | children.SourceFailed]) -> None:
        if isinstance(answer.result(), children.SourceFailed):
            _release(kept, effect.ref, pending)

    pending.answer.add_done_callback(finished)


def _fallback(found: Resolved | None, refused: Exception | None) -> Resolved | None:
    if refused is not None:
        raise refused
    return found


def _start(
    pending: Pending, stream: Callable[[], Resolved] | None
) -> tuple[Resolved | None, Exception | None]:
    if stream is None or pending.ready.done():
        return None, None
    pending.can_stream = False
    pending.deck_deadline = children.clock() + WAIT
    try:
        return stream(), None
    except Exception as error:
        return None, error


def _retry_stream(
    target: str, pending: Pending, stream: Callable[[], Resolved] | None
) -> Resolved | None:
    if not pending.can_stream or stream is None:
        return None
    pending.can_stream = False
    try:
        found = stream()
    except HANDLED as error:
        _said(target, error)
        found = None
    return found


def _wait(
    download: Pending,
    progressive: bool,
    timeout: float,
    wanted: Callable[[], None],
) -> None:
    deadline = download.deck_deadline or children.clock() + timeout
    left = deadline - children.clock()
    waiting: Future[Any] = download.ready if progressive else download.answer
    while not wait([waiting], timeout=min(left, RECHECK)).done:
        wanted()
        left = deadline - children.clock()
        if left <= 0:
            raise TimeoutError
    wanted()


def _watch(
    target: str, pending: Pending, playing: Growing, wanted: Callable[[], None]
) -> None:
    def ended(done: Future[Mapping[str, Any] | children.SourceFailed]) -> None:
        if playing.finished:
            return
        answer = done.result()
        with contextlib.suppress(children.NotRequested):
            wanted()
            known = isinstance(answer, children.SourceFailed)
            _report(target, answer if known else KeyError())

    pending.answer.add_done_callback(ended)


def audio(
    effect: Resolve,
    target: str,
    wanted: Callable[[], None],
    stream: Callable[[], Resolved] | None = None,
    *,
    retrying: bool = False,
) -> Resolved | None:
    timeout = PREPARE if effect.lane == "transition.next" else WAIT
    pending = None
    refused = None
    found = None
    try:
        download = _pending(effect, target, timeout, retrying, wanted)
        if download is None:
            return None
        wanted()
        failed = effect.stream_error is not None
        if failed and download.served:
            return _retry_stream(target, download, stream)
        found, refused = _start(download, None if retrying or failed else stream)
        if found is not None and not download.answer.done():
            return found
        _wait(download, effect.lane == "deck.load" and not retrying, timeout, wanted)
        pending = download
        if (
            not pending.answer.done()
            and (growing := pending.ready.result()) is not None
        ):
            pending.served = True
            _watch(target, pending, growing, wanted)
            return Resolved(effect, growing, target)
        answer = pending.answer.result()
        if isinstance(answer, children.SourceFailed):
            raise answer
        hit = children.hit(answer["hit"])
        file = Path(pending.folder.name) / answer["file"]
        if hit.ref != effect.ref or file.name != answer["file"]:
            raise KeyError
        if not file.is_file() or not file.stat().st_size:
            raise FileNotFoundError
    except HANDLED as error:
        if pending:
            _release(kept, effect.ref, pending)
        _report(target, error)
        return _fallback(found, refused)
    pending.served = True
    stream_file = pending.completed(file)
    return Resolved(
        effect, stream_file, target, hit.duration, hit.title, hit.channel, hit.thumb
    )
