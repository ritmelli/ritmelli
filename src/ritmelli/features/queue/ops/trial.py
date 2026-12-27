from dataclasses import replace
from typing import Final, Protocol

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.state import Entry, QueueState, Waiting


class TryingSimilar(Waiting):
    """The interrupted track and the queue before a recommendation took the deck."""

    def __init__(
        self, track: Track, seconds: float, entry: Entry | None, before: QueueState, /
    ) -> None:
        super().__init__(track, seconds, entry=entry)
        self.before: Final = before


class _Edit(Protocol):
    def __call__[T: Entry | Track](self, each: T, /) -> T | None: ...


def edit_history(queue: QueueState, edit: _Edit, /) -> QueueState:
    def edited(history: tuple[Track, ...]) -> tuple[Track, ...]:
        return tuple(changed for track in history if (changed := edit(track)))

    waiting = queue.waiting
    if waiting:
        track = edit(waiting.track) or waiting.track
        entry = waiting.entry and edit(waiting.entry)
        if isinstance(waiting, TryingSimilar):
            before = waiting.before
            saved = replace(before, history=edited(before.history))
            waiting = TryingSimilar(track, waiting.seconds, entry, saved)
        else:
            waiting = replace(waiting, track=track, entry=entry)
    return replace(queue, history=edited(queue.history), waiting=waiting)
