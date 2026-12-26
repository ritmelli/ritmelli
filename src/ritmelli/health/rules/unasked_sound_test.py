from dataclasses import replace

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.window.state import WindowState
from ritmelli.health.rules.unasked_sound import (
    sounds_while_closing,
    sounds_while_paused,
    sounds_while_stopped,
)
from ritmelli.health.wrong_on_deck_test import DECK, PLAYING, watch
from ritmelli.kernel import State

UNASKED = (sounds_while_paused, sounds_while_stopped, sounds_while_closing)
PAUSED = State().put(replace(DECK, status="paused"))
CLOSED = State().put(PlaybackState()).put(WindowState(closing=True))


@pytest.mark.parametrize(
    ("state", "case"),
    [
        (PAUSED, "paused"),
        (State().put(PlaybackState()), "stopped"),
        (State().put(replace(DECK, status="ended")), "stopped"),
        (CLOSED, "closing"),
    ],
)
def test_one_rule_tells_a_deck_that_sounds_unasked_until_it_stops_also_when_it_repeats(
    state: State, case: str, recorded: Told
) -> None:
    goes_on = [(state, at) for at in (156.5, 157.5, 0.5, 1.5)]
    for check in UNASKED:
        watch(check, *goes_on)
    assert recorded == []
    for check in UNASKED:
        watch(check, *goes_on, (state, 2.5), (state, 2.5))
    of_youtube = state[PlaybackState].track is not None
    at = {"at_seconds": 2.5} if of_youtube else {}
    where = {"shelf": False, "youtube": of_youtube, "repeat": False, **at}
    code = f"playback.sounds_while_{case}"
    assert [(each["code"], each["numbers"]) for each in recorded] == [
        (code, {"over": False, **where}),
        (code, {"over": True, "lasted_seconds": 4.0}),
    ]


def test_a_pause_between_two_looks_is_not_told(recorded: Told) -> None:
    watch(sounds_while_paused, (PLAYING, 10.0), *[(PAUSED, 10.4)] * 6)
    assert recorded == []


def test_a_track_that_plays_is_not_told_nor_one_that_goes_on_while_the_next_loads(
    recorded: Told,
) -> None:
    loading = State().put(replace(DECK, status="loading"))
    for check in UNASKED:
        for state in (PLAYING, loading):
            watch(check, *[(state, float(second)) for second in range(7)])
    assert recorded == []
