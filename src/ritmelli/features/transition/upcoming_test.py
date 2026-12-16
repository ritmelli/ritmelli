from dataclasses import replace

from ritmelli.audio.effects import MarkDeck
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import ARMED, MOVED, ONE, PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_deck_handed_over_test import (
    HANDED,
    SIMILAR,
    TWO,
)
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_transition_ended import transition_ended
from ritmelli.features.transition.on_transition_ended_test import ENDED, MARK
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import State
from ritmelli.sources.effects import PrepareAudio

FIRST = State().put(QueueState(items=(SIMILAR,)))
PLAYING = FIRST.put(PlaybackState(ONE, "playing"))
WAITING = TransitionState(stage="waiting")
EARLY = PrepareAudio(SIMILAR.ref, ONE.ref)


def test_the_recommendation_can_arrive_before_or_after_playback_starts() -> None:
    started = deck_changed(PLAYING, MOVED)
    assert started.effects == (MarkDeck(20.0, lane="transition.mark"), EARLY)
    assert started.state[TransitionState] == WAITING
    assert next_changed(PLAYING.put(WAITING), NextChanged()).effects == (EARLY,)


def test_the_end_of_an_overlap_prepares_the_following_recommendation() -> None:
    two = replace(TWO, similar=True, duration=300.0)
    armed = replace(ARMED, armed=Armed(two, PLAN))
    queued = PLAYING.put(QueueState(items=(two, SIMILAR))).put(armed)
    state = deck_handed_over(queued, HANDED).state
    assert not next_changed(state, NextChanged()).effects
    done = transition_ended(state, ENDED)
    assert done.effects == (MARK, PrepareAudio(SIMILAR.ref, TWO.ref))


def test_only_a_youtube_recommendation_at_the_front_is_prepared_while_waiting() -> None:
    waiting = PLAYING.put(WAITING)
    manual = replace(SIMILAR, similar=False)
    local = replace(SIMILAR, ref="shelf:one")
    for items in ((), (manual, SIMILAR), (local, SIMILAR)):
        state = waiting.put(QueueState(items=items))
        assert not next_changed(state, NextChanged()).effects
    for state in (PLAYING, FIRST.put(WAITING)):
        assert not next_changed(state, NextChanged()).effects
