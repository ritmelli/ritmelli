"""Keep the upcoming autoplay track off the shelf. A transition and the deck
can ask for the same audio while it is still being prepared."""

import contextlib
import stat
import sys
from collections import OrderedDict
from collections.abc import Callable, Mapping
from concurrent.futures import Future, wait
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Any

from ritmelli import diagnostics
from ritmelli.audio.growing import Growing
from ritmelli.features.queue.ops.video_id import VIDEO
from ritmelli.kernel import Constant
from ritmelli.ports.ffmpeg.tuning import FREEZE_S
from ritmelli.sources import children
from ritmelli.sources.effects import PrepareAudio, Resolve, Resolved

KEEP = Constant(3, "tracks", why="The outgoing track, the incoming one and the next.")
WAIT = Constant(11, "s", why="Leave time to ask for a stream within the deck deadline.")
PREPARE = Constant(30, "s", why="A transition can wait longer while the deck plays.")
HUNG = Constant(30, "s", why="The most a deck plays with no more of its file coming.")
RECHECK = Constant(
    0.25, "s", why="See soon that the queue or the deck changed during a download."
)
HANDLED = (OSError, KeyError, TypeError, children.SourceFailed)


class Life:
    """A download goes on while a request waits for it, and while the deck reads its
    file, until it is HUNG, or gave nothing for FREEZE_S and the deck is dry. To seek,
    the deck closes the file: while the song is still on the deck, it has WAIT to open
    the file again."""

    def __init__(self, seconds: float) -> None:
        self._read = self._piece = children.clock()
        self.ends = [self._piece + seconds]
        self._deck: tuple[Growing, Callable[[], None], Callable[[], bool]] | None = None

    def grew(self) -> None:
        self._piece = children.clock()

    def play(
        self, stream: Growing, wanted: Callable[[], None], dry: Callable[[], bool]
    ) -> None:
        self._read = children.clock()
        self._deck = stream, wanted, dry

    def left(self) -> float:
        now = children.clock()
        ends = [*self.ends]
        if self._deck is not None:
            stream, wanted, dry = self._deck
            hung = self._piece + (FREEZE_S if dry() else HUNG)
            if stream.has_reader:
                self._read = now
                ends.append(hung)
            with contextlib.suppress(children.NotRequested):
                wanted()
                ends.append(min(self._read + WAIT, hung))
        return min(max(ends) - now, RECHECK)


@dataclass
class Pending:
    folder: TemporaryDirectory[str]
    answer: Future[Mapping[str, Any] | children.SourceFailed]
    ready: Future[Growing | None]
    life: Life
    served: bool = False
    can_stream: bool = True
    deck_deadline: float | None = None


kept: OrderedDict[str, Pending] = OrderedDict()
evicted: dict[str, Pending] = {}
lock = Lock()


def _release(cache: dict[str, Pending], ref: str, old: Pending) -> None:
    with lock:
        if cache.get(ref) is old:
            cache.pop(ref).folder.cleanup()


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


def _download(target: str, timeout: float) -> Pending:
    folder = TemporaryDirectory(prefix="ritmelli-next-", ignore_cleanup_errors=True)
    pending = Pending(folder, Future(), Future(), Life(timeout))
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
            pending.life.grew()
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
        children.once("youtube", request, pending.life.left, progress, finish)
    except OSError as error:
        folder.cleanup()
        error.add_note("the child did not start")
        raise
    return pending


def _pending(
    effect: Resolve,
    target: str,
    timeout: float,
    retrying: bool,
    wanted: Callable[[], bool] | None = None,
) -> Pending | None:
    with lock:
        if wanted is not None and not wanted():
            return None
        if retrying:
            previous = kept.get(effect.ref)
            return previous if previous and not previous.served else None
        if effect.on_air in kept:
            kept.move_to_end(effect.on_air)
        if effect.stream_error is not None:
            return kept.get(effect.ref)
        saved = kept.pop(effect.ref, None) or evicted.pop(effect.ref, None)
        pending = saved or _download(target, timeout)
        if saved and effect.lane == "deck.load":
            pending = Pending(saved.folder, saved.answer, saved.ready, saved.life)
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
    pending.life.ends.append(pending.deck_deadline)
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
    download.life.ends.append(deadline)
    left = deadline - children.clock()
    waiting: Future[Any] = download.ready if progressive else download.answer
    try:
        while not wait([waiting], timeout=min(left, RECHECK)).done:
            wanted()
            left = deadline - children.clock()
            if left <= 0:
                raise TimeoutError
        wanted()
    except Exception:
        download.life.ends.remove(deadline)
        raise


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
    dry: Callable[[], bool] = lambda: False,
) -> Resolved | None:
    timeout = PREPARE if effect.lane == "transition.next" else WAIT
    pending = None
    refused = None
    found = None
    try:
        download = _pending(effect, target, timeout, retrying)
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
            pending.life.play(growing, wanted, dry)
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
    return Resolved(
        effect, str(file), target, hit.duration, hit.title, hit.channel, hit.thumb
    )
