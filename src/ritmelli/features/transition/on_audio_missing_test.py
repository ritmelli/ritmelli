from dataclasses import replace

import pytest

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.next_changed import next_changed as front_changed
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_audio_missing import audio_missing
from ritmelli.features.transition.on_deck_changed_test import ONE
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import TWO as OTHER
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage.effects import AudioMissing, FindAudio

MISSING = AudioMissing(FindAudio("R2", lane="transition.next"))
RECORD = Record("R2", "Two", 180.0, "AbcdefghijK", None, None, "2026-01-01")
VIDEO = "youtube:AbcdefghijK"
HEAD = Entry("q5", "shelf:R2", "Mine", 181.0)
FINDING = TransitionState(stage="finding", qid="q5")
PLAYING = State().put(LibraryState(shelf=(RECORD,))).put(PlaybackState(ONE, "playing"))


@pytest.mark.parametrize(("similar", "on_air"), [(False, None), (True, ONE.ref)])
def test_the_next_song_whose_file_is_gone_is_prepared_from_its_stream(
    similar: bool, on_air: str | None
) -> None:
    head = replace(HEAD, similar=similar)
    start = PLAYING.put(QueueState(items=(head, OTHER), shuffle=True)).put(FINDING)
    streamed = QueueState(items=(replace(head, ref=VIDEO), OTHER), shuffle=True)
    asked = Resolve(VIDEO, lane="transition.next", similar=similar, on_air=on_air)
    missed = audio_missing(start, MISSING)
    assert missed == Outcome(start.put(streamed), effects=(asked,))
    late = NextChanged(swapped=True)
    assert next_changed(missed.state, late) == Outcome(missed.state)
    assert audio_missing(missed.state, MISSING) == Outcome(missed.state)
    ready = resolved(missed.state, Resolved(asked, "memory:two")).state
    assert ready[TransitionState].stage == "planning"
    assert next_changed(ready, late) == Outcome(ready)


def test_a_missing_file_of_a_song_that_is_no_longer_next_changes_nothing() -> None:
    again, swapped = replace(HEAD, qid="q6"), replace(HEAD, ref="youtube:album000001")
    moments = (
        ((again, OTHER), FINDING),
        ((swapped, OTHER), FINDING),
        ((HEAD, OTHER), replace(FINDING, stage="planning")),
        ((HEAD,), TransitionState(stage="waiting")),
    )
    for items, transition in moments:
        start = PLAYING.put(QueueState(items=items)).put(transition)
        assert audio_missing(start, MISSING) == Outcome(start)


def test_a_missing_file_reported_while_away_can_still_fall_back_on_return() -> None:
    first = PLAYING.put(QueueState((HEAD, OTHER))).put(FINDING)
    moved = first.put(QueueState((OTHER, HEAD)))
    [away] = front_changed(first, moved)
    missed = audio_missing(moved, MISSING)
    assert missed == Outcome(moved.put(TransitionState(stage="due")))
    returned = missed.state.put(first[QueueState])
    [back] = front_changed(moved, returned)
    renewed = next_changed(returned, away)
    assert renewed == Outcome(first, (MISSING.of,))
    fallback = audio_missing(renewed.state, MISSING)
    assert fallback.effects == (Resolve(VIDEO, lane="transition.next"),)
    assert next_changed(fallback.state, back) == Outcome(fallback.state)
