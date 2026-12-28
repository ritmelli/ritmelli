"""Keep the upcoming autoplay track off the shelf. A transition and the deck
can ask for the same audio while it is still being prepared."""

import contextlib
import stat
import sys
from collections import OrderedDict
from collections.abc import Callable, Mapping
from concurrent.futures import Future, wait
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Any

from ritmelli import diagnostics
from ritmelli.audio.growing import Growing
from ritmelli.features.queue.ops.too_long import DAY
from ritmelli.features.queue.ops.video_id import VIDEO
from ritmelli.kernel import Constant
from ritmelli.sources import children
from ritmelli.sources.effects import PrepareAudio, Resolve, Resolved

KEEP = Constant(3, "tracks", why="The outgoing track, the incoming one and the next.")
WAIT = Constant(11, "s", why="Leave time to ask for a stream within the deck deadline.")
BACKUP_WAIT = Constant(14, "s", why="A skip and STUCK_LOADING_S must end after it.")
PREPARE = Constant(30, "s", why="A transition can wait longer while the deck plays.")
RECHECK = Constant(
    0.25, "s", why="Release a worker when the queue changes during a download."
)
HANDLED = (OSError, KeyError, TypeError, children.SourceFailed)


@dataclass
class Pending:
    folder: TemporaryDirectory[str]
    answer: Future[Mapping[str, Any] | children.SourceFailed]
    ready: Future[Growing | None]
    served: bool = False
    can_stream: bool = True
    deck_deadline: float | None = None
    replaced: bool = False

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


def _drop_failed(effect: Resolve, answer: Future[Any]) -> None:
    if effect.similar or not isinstance(answer.result(), children.SourceFailed):
        return
    with lock:
        if (held := kept.get(effect.ref)) and held.answer is answer:
            kept.pop(effect.ref).discard()


def _said(target: str, error: Exception, subject: str = "autoplay") -> None:
    print(f"{subject}: {type(error).__name__} preparing {target}", file=sys.stderr)


def _report(target: str, error: Exception, subject: str = "autoplay") -> None:
    _said(target, error, subject)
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
    pending = Pending(folder, Future(), Future())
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
        children.once("youtube", request, timeout, progress, finish)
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
    start: Callable[[], None] | None = None,
) -> Pending | None:
    with lock:
        if wanted is not None and not wanted():
            return None
        if start is not None:
            start()
        if effect.similar and retrying:
            previous = kept.get(effect.ref)
            return previous if previous and not previous.served else None
        if effect.on_air in kept:
            kept.move_to_end(effect.on_air)
        if effect.similar and effect.stream_error is not None:
            return kept.get(effect.ref)
        saved = kept.pop(effect.ref, None) or evicted.pop(effect.ref, None)
        if saved and effect.stream_error is not None and saved.answer.done():
            if isinstance(saved.answer.result(), children.SourceFailed):
                saved.discard()
                saved = None
        pending = saved or _download(target, timeout)
        if saved and effect.lane == "deck.load":
            saved.replaced = True
            pending = Pending(saved.folder, saved.answer, saved.ready)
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
    pending: Pending, playing: Growing, wanted: Callable[[], None], subject: str
) -> None:
    def ended(done: Future[Mapping[str, Any] | children.SourceFailed]) -> None:
        if playing.finished or pending.replaced:
            return
        answer = done.result()
        with contextlib.suppress(children.NotRequested):
            wanted()
            known = isinstance(answer, children.SourceFailed)
            _report(Path(playing).stem, answer if known else KeyError(), subject)

    pending.answer.add_done_callback(ended)


def _limits(effect: Resolve) -> tuple[float, float, str]:
    if not effect.similar:
        return BACKUP_WAIT, DAY, "backup"
    timeout = PREPARE if effect.lane == "transition.next" else WAIT
    return timeout, timeout, "autoplay"


def audio(
    effect: Resolve,
    target: str,
    wanted: Callable[[], None],
    stream: Callable[[], Resolved] | None = None,
    start: Callable[[], None] | None = None,
    *,
    retrying: bool = False,
) -> Resolved | None:
    timeout, limit, subject = _limits(effect)
    pending = None
    refused = None
    found = None
    try:
        download = _pending(effect, target, limit, retrying, start=start or wanted)
        if download is None:
            return None
        download.answer.add_done_callback(partial(_drop_failed, effect))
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
            _watch(pending, growing, wanted, subject)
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
        _report(target, error, subject)
        return _fallback(found, refused)
    pending.served = True
    return Resolved(
        effect, str(file), target, hit.duration, hit.title, hit.channel, hit.thumb
    )
