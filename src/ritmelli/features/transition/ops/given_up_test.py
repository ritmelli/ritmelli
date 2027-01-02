from dataclasses import replace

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

Mix = tuple[tuple[str, str | None], ...]

ON_AIR = Track("youtube:abcdefghijk", "Opening night", 120.0, "Singer")
ONE_WITH_NO_CHANNEL: Mix = (
    ("Band - Amber", None),
    ("Band - Birch", "Band"),
    ("Singer - Cedar", "Singer"),
    ("Band - Dahlia", "Band"),
    ("Singer - Elder", "Singer"),
    ("Band - Fern", "Band"),
)
TWO_WITH_NO_CHANNEL: Mix = (
    ("Amber road", None),
    ("Birch road", None),
)


def _lookups(mix: Mix, reason: str, *, cut: bool = False) -> list[str]:
    hits = (
        Hit(f"youtube:song{at:07}", title, 210.0, channel, None)
        for at, (title, channel) in enumerate(mix)
    )
    rows = tuple(Similar(each, None) for each in hits)
    due = State().put(PlaybackState(ON_AIR, "playing")).put(AutoplayState(found=rows))
    asked = order_by_tempo(due.put(TransitionState(stage="due"))).state
    left, log = find_next(asked), list[str]()
    while left.effects and len(log) < 7:
        match left.effects:
            case (Resolve(ref) as lookup,):
                log.append(ref[-1])
                stream = Resolved(lookup, "https://a.example/song", channel="Singer")
                left = resolved(left.state, stream)
            case (PrepareTransition() as plan,):
                deck = replace(left.state[PlaybackState], starting=cut)
                failed = TransitionFailed(plan, reason)
                left = transition_failed(left.state.put(deck), failed)
            case (Wait() as wait,):
                log.append("|")
                left = waited(left.state, Waited(wait, ""))
            case _:
                raise AssertionError(left.effects)
    return log


@pytest.mark.parametrize(
    ("mix", "reason", "lookups"),
    [
        (ONE_WITH_NO_CHANNEL, "short_start", "0 1 | 1 | 1 |"),
        (ONE_WITH_NO_CHANNEL, "no_end", "0 1"),
        (TWO_WITH_NO_CHANNEL, "short_start", "0 1 | 0 | 0 |"),
        (TWO_WITH_NO_CHANNEL, "no_end", "0 1 | 0"),
    ],
)
def test_a_song_that_failed_comes_back_only_after_the_wait(
    mix: Mix, reason: str, lookups: str
) -> None:
    assert _lookups(mix, reason) == lookups.split()
    assert _lookups(mix, reason, cut=True) == ["0"]
