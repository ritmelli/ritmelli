from collections.abc import Callable, Iterable
from typing import Final, Self, TypeGuard

from ritmelli.features.playback.state import Track


class _Trial[T](tuple[T, ...]):
    """The bounded list while a recommendation loads, with the list to restore."""

    def __new__(cls, current: Iterable[T], _before: tuple[T, ...] = (), /) -> Self:
        return super().__new__(cls, current)

    def __init__(self, _current: Iterable[T], before: tuple[T, ...] = (), /) -> None:
        self.before: Final = before


def trial[T](current: tuple[T, ...], before: tuple[T, ...], /) -> tuple[T, ...]:
    return _Trial(current, before) if len(current) == len(before) else current


def in_trial[T](current: tuple[T, ...], /) -> TypeGuard[_Trial[T]]:
    return isinstance(current, _Trial)


def edit_history(
    history: tuple[Track, ...],
    edit: Callable[[tuple[Track, ...]], tuple[Track, ...]],
    /,
) -> tuple[Track, ...]:
    changed = edit(history)
    if in_trial(history):
        return _Trial(changed, edit(history.before))
    return changed
