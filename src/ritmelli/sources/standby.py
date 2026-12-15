"""Keep the upcoming autoplay track off the shelf. A transition and the deck
can ask for the same audio while it is still being prepared."""

import sys
from collections import OrderedDict
from collections.abc import Callable, Mapping
from concurrent.futures import Future, wait
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Any

from ritmelli.kernel import Constant
from ritmelli.sources import children
from ritmelli.sources.effects import Resolve, Resolved

KEEP = Constant(3, "tracks", why="The outgoing track, the incoming one and the next.")
WAIT = Constant(11, "s", why="Leave time to ask for a stream within the deck deadline.")
PREPARE = Constant(30, "s", why="A transition can wait longer while the deck plays.")
RECHECK = Constant(
    0.25, "s", why="Release a worker when the queue changes during a download."
)


@dataclass
class Pending:
    folder: TemporaryDirectory[str]
    answer: Future[Mapping[str, Any] | children.SourceFailed]
    deck_deadline: float | None = None


kept: OrderedDict[str, Pending] = OrderedDict()
lock = Lock()


def _pending(effect: Resolve, target: str, timeout: float) -> Pending:
    with lock:
        if effect.on_air and effect.on_air in kept:
            kept.move_to_end(effect.on_air)
        if effect.stream_error is not None:
            return kept[effect.ref]
        if effect.ref in kept:
            kept.move_to_end(effect.ref)
            return kept[effect.ref]
        folder = TemporaryDirectory(prefix="ritmelli-next-", ignore_cleanup_errors=True)
        pending = Pending(folder, Future())
        request = {"op": "download", "target": target, "folder": folder.name}
        try:
            children.once(
                "youtube", request, timeout, lambda _: None, pending.answer.set_result
            )
        except OSError:
            folder.cleanup()
            raise
        kept[effect.ref] = pending
        if len(kept) > KEEP:
            _, old = kept.popitem(last=False)
            old.answer.add_done_callback(lambda _: old.folder.cleanup())
        return pending


def _start(
    pending: Pending, stream: Callable[[], Resolved] | None, deadline: float
) -> tuple[Resolved | None, Exception | None]:
    if stream is None or pending.answer.done() or pending.deck_deadline is not None:
        return None, None
    pending.deck_deadline = deadline
    try:
        return stream(), None
    except Exception as error:
        return None, error


def audio(
    effect: Resolve,
    target: str,
    wanted: Callable[[], None],
    stream: Callable[[], Resolved] | None = None,
) -> Resolved | None:
    timeout = PREPARE if effect.lane == "transition.next" else WAIT
    pending = None
    refused = None
    found = None
    try:
        download = _pending(effect, target, timeout)
        wanted()
        deadline = download.deck_deadline or children.clock() + timeout
        found, refused = _start(download, stream, deadline)
        if found is not None and not download.answer.done():
            return found
        while not wait([download.answer], timeout=RECHECK).done:
            wanted()
            if children.clock() >= deadline:
                raise TimeoutError
        pending = download
        answer = pending.answer.result()
        if isinstance(answer, children.SourceFailed):
            raise answer
        hit = children.hit(answer["hit"])
        file = Path(pending.folder.name) / answer["file"]
        if hit.ref != effect.ref or file.name != answer["file"]:
            raise children.SourceFailed("wrong autoplay track")
        if not file.is_file() or not file.stat().st_size:
            raise FileNotFoundError
        return Resolved(
            effect, str(file), target, hit.duration, hit.title, hit.channel, hit.thumb
        )
    except (OSError, KeyError, TypeError, children.SourceFailed) as error:
        with lock:
            if pending and pending.answer.done() and pending is kept.get(effect.ref):
                kept.pop(effect.ref).folder.cleanup()
        print(f"autoplay: {type(error).__name__} preparing {target}", file=sys.stderr)
        if refused is not None:
            raise refused from error
        return found
