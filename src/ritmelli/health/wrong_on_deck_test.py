from dataclasses import replace
from itertools import pairwise

from ritmelli.audio.messages import RATE
from ritmelli.audio.mock import meter
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.health.episode import Episode
from ritmelli.health.episode_test import look
from ritmelli.health.rule import Check, Look, Wrong, rules
from ritmelli.health.rules.stuck_loading_test import TRACK
from ritmelli.health.wrong_on_deck import NEAR_END_S, wrong_on_deck
from ritmelli.kernel import State
from ritmelli.reports.allowlist import rounded

DECK = PlaybackState(TRACK, "playing", anchor=Anchor(480, 0.0))
PLAYING = State().put(DECK)


def heard(at: int, state: State, seconds: float, /) -> Look:
    return look(float(at), state)._replace(meter=meter(at * RATE, seconds))


def watch(check: Check, /, *seen: tuple[State, float]) -> None:
    """One look a second: what the app says, and the second its deck is at."""
    [found] = [each for each in rules if each.check is check]
    episode = Episode(found, [])
    looks = [heard(at, state, seconds) for at, (state, seconds) in enumerate(seen)]
    for before, now in pairwise(looks):
        episode.see(now, before)


def test_it_says_the_kind_of_the_track_and_no_second_that_gives_its_length() -> None:
    link = Track("youtube:https://example.com/Nome Secreto", "fulano")
    far = Track("shelf:dQw4w9WgXcQ", "Nome Secreto", 20.5 + NEAR_END_S)
    near = Track("youtube:dQw4w9WgXcQ", "fulano", 19.5 + NEAR_END_S)
    next_loads = replace(DECK, status="loading", starting=True)
    said = {"shelf": False, "youtube": False, "repeat": False}
    at = {"at_seconds": 20.5}
    for deck, kind in (
        (DECK, {"youtube": True, **at}),
        (PlaybackState(far), {"shelf": True, **at}),
        (PlaybackState(near), {"youtube": True}),
        (PlaybackState(link), {"youtube": False}),
        (next_loads, {"youtube": True}),
        (PlaybackState(anchor=Anchor(480, 12.0), repeat=True), {"repeat": True}),
    ):
        now = heard(1, State().put(deck), 20.5)
        assert wrong_on_deck(now) == Wrong(deck.anchor, said | kind)
    assert rounded(60.0 + NEAR_END_S) == 60.0 + NEAR_END_S
