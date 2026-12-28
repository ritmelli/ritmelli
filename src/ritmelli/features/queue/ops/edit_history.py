from collections.abc import Callable
from dataclasses import replace
from typing import Final, Self

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.state import Entry, QueueState, Waiting

type Ahead = frozenset[str]


class TryingSimilar(Waiting):
    """Queue IDs ahead of the trial in the visible and built orders can differ."""

    def __init__(
        self, held: Waiting, before: QueueState, ahead: Ahead, built: Ahead
    ) -> None:
        super().__init__(held.track, held.seconds, entry=held.entry)
        self.before: Final = before
        self.ahead: Final = ahead
        self.built: Final = built

    def __eq__(self, other: object) -> bool:
        return isinstance(other, TryingSimilar) and vars(self) == vars(other)

    def ordered(self, ahead: Ahead, built: Ahead) -> Self:
        return type(self)(self, self.before, ahead, built)


def edit_history(
    queue: QueueState, edit: Callable[[Track], Track | None], entry: Entry | None, /
) -> QueueState:
    def edited(history: tuple[Track, ...]) -> tuple[Track, ...]:
        return tuple(changed for track in history if (changed := edit(track)))

    if waiting := queue.waiting:
        track = edit(waiting.track) or waiting.track
        held = Waiting(track, waiting.seconds, waiting.tries, entry)
        if isinstance(waiting, TryingSimilar):
            before = waiting.before
            saved = replace(before, history=edited(before.history))
            held = TryingSimilar(held, saved, waiting.ahead, waiting.built)
        waiting = held
    return replace(queue, history=edited(queue.history), waiting=waiting)
