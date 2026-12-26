from dataclasses import replace

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.playback.state import Anchor, PlaybackState
from ritmelli.features.window.state import WindowState
from ritmelli.health.rule import Check
from ritmelli.health.rules.unasked_sound import (
    sounds_while_closing,
    sounds_while_paused,
    sounds_while_stopped,
)
from ritmelli.health.wrong_on_deck_test import DECK, PLAYING, watch
from ritmelli.kernel import State

PAUSED = State().put(replace(DECK, status="paused"))


@pytest.mark.parametrize(
    ("check", "state", "case"),
    [
        (sounds_while_paused, PAUSED, "paused"),
        (sounds_while_stopped, State().put(PlaybackState()), "stopped"),
        (sounds_while_stopped, State().put(replace(DECK, status="ended")), "stopped"),
        (sounds_while_closing, PLAYING.put(WindowState(closing=True)), "closing"),
    ],
)
def test_a_deck_that_sounds_unasked_is_told_until_it_stops_also_when_it_repeats(
    check: Check, state: State, case: str, recorded: Told
) -> None:
    goes_on = [(state, at) for at in (156.5, 157.5, 0.5, 1.5)]
    watch(check, *goes_on)
    assert recorded == []
    watch(check, *goes_on, (state, 2.5), (state, 2.5))
    of_youtube = state[PlaybackState].track is not None
    where = {"shelf": False, "youtube": of_youtube, "at_seconds": 2.5, "repeat": False}
    code = f"playback.sounds_while_{case}"
    assert [(each["code"], each["numbers"]) for each in recorded] == [
        (code, {"over": False, **where}),
        (code, {"over": True, "lasted_seconds": 4.0}),
    ]


def test_a_pause_between_two_looks_and_seeks_while_paused_are_not_told(
    recorded: Told,
) -> None:
    watch(sounds_while_paused, (PLAYING, 10.0), *[(PAUSED, 10.4)] * 6)
    sought = [replace(DECK, status="paused", anchor=Anchor(at, 9.0)) for at in range(6)]
    watch(
        sounds_while_paused,
        *[(State().put(deck), 30.0 * at) for at, deck in enumerate(sought)],
    )
    assert recorded == []


def test_a_track_that_plays_is_not_told_nor_one_that_goes_on_while_the_next_loads(
    recorded: Told,
) -> None:
    loading = State().put(replace(DECK, status="loading"))
    for check in (sounds_while_paused, sounds_while_stopped, sounds_while_closing):
        for state in (PLAYING, loading):
            watch(check, *[(state, float(second)) for second in range(7)])
    assert recorded == []
