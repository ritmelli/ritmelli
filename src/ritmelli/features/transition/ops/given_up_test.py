import pytest

from ritmelli.audio.effects import PrepareTransition, TransitionFailed
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_transition_failed import transition_failed
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import Hit, Resolve, Resolved, Similar

ON_AIR = Track("youtube:abcdefghijk", "Opening night", 120.0, "Singer")


def _row(at: int, channel: str | None) -> Similar:
    title = f"Road number {at}" if channel is None else f"{channel} - Road {at}"
    return Similar(Hit(f"youtube:road{at:07}", title, 210.0, channel, None), None)


def _lookups(mix: tuple[str | None, ...], reason: str) -> list[str]:
    rows = tuple(_row(at, channel) for at, channel in enumerate(mix))
    due = State().put(PlaybackState(ON_AIR, "playing")).put(AutoplayState(found=rows))
    asked = order_by_tempo(due.put(TransitionState(stage="due"))).state
    left, log = find_next(asked), list[str]()
    while left.effects and len(log) < 7:
        match left.effects:
            case (Resolve(ref) as lookup,):
                log.append(ref[-1])
                stream = Resolved(lookup, "https://a.example/road", channel="Singer")
                left = resolved(left.state, stream)
            case (PrepareTransition() as plan,):
                left = transition_failed(left.state, TransitionFailed(plan, reason))
            case (Wait(seconds) as wait,):
                log.append(f"{seconds:g} s")
                left = waited(left.state, Waited(wait, ""))
            case _:
                raise AssertionError(left.effects)
    return log


@pytest.mark.parametrize(
    ("mix", "reason", "lookups"),
    [
        (
            (None, "Band", "Singer", "Band", "Singer", "Band"),
            "short_start",
            ["0", "1", "20 s", "1", "20 s", "1", "20 s"],
        ),
        ((None, "Band", "Singer"), "no_end", ["0", "1"]),
        (
            (None, None, "Singer"),
            "short_start",
            ["0", "1", "20 s", "0", "20 s", "0", "20 s"],
        ),
        ((None, None, "Band"), "no_end", ["0", "1", "20 s", "2"]),
    ],
)
def test_a_song_that_failed_comes_back_only_after_a_wait(
    mix: tuple[str | None, ...], reason: str, lookups: list[str]
) -> None:
    assert _lookups(mix, reason) == lookups
