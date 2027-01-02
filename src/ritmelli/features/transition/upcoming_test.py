from dataclasses import replace

from ritmelli.features.library.state import LibraryState, Record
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
from ritmelli.features.transition.on_deck_marked_test import MARKED, WAITING
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_transition_ended import transition_ended
from ritmelli.features.transition.on_transition_ended_test import ENDED, MARK
from ritmelli.features.transition.ops.quiet import quiet
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import PrepareAudio

FIRST = State().put(QueueState(items=(SIMILAR,)))
PLAYING = FIRST.put(PlaybackState(ONE, "playing"))
EARLY = PrepareAudio(SIMILAR.ref, ONE.ref)


def test_the_recommendation_can_arrive_before_or_after_playback_starts() -> None:
    started = deck_changed(PLAYING, MOVED)
    assert started.effects == (MARKED.of, EARLY)
    assert started.state[TransitionState] == WAITING
    link = replace(ONE, ref="youtube:https://youtu.be/abcdefghijk", video="abcdefghijk")
    waiting = PLAYING.put(WAITING).put(PlaybackState(link, "playing"))
    early = replace(EARLY, on_air="youtube:abcdefghijk")
    assert next_changed(waiting, NextChanged()) == Outcome(
        waiting.put(replace(WAITING, burst="asked")), effects=(early, quiet())
    )


def test_the_end_of_an_overlap_prepares_the_following_recommendation() -> None:
    two = replace(TWO, similar=True, duration=300.0)
    armed = replace(ARMED, armed=Armed(two, PLAN))
    queued = PLAYING.put(QueueState(items=(two, SIMILAR))).put(armed)
    state = deck_handed_over(queued, HANDED).state
    assert not next_changed(state, NextChanged()).effects
    assert not upcoming(state)
    done = transition_ended(state, ENDED)
    assert done.effects == (MARK, PrepareAudio(SIMILAR.ref, TWO.ref))


def test_only_a_youtube_recommendation_at_the_front_is_prepared_while_waiting() -> None:
    waiting = PLAYING.put(WAITING)
    local = replace(SIMILAR, qid="q3", ref="shelf:one")
    for items in ((), (TWO, SIMILAR), (local, SIMILAR)):
        state = waiting.put(QueueState(items=items))
        assert next_changed(state, NextChanged()) == Outcome(state)
    missed = PLAYING.put(TransitionState(burst="asked"))
    four = Record("r4", "Four", 180.0, "ccccccccccc", None, None, "2026-01-01")
    saved = waiting.put(LibraryState(shelf=(four,)))
    for state in (PLAYING, missed, FIRST.put(WAITING), saved):
        assert next_changed(state, NextChanged()) == Outcome(state)
