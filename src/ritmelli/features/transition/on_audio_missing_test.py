from dataclasses import replace

import pytest

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_audio_missing import audio_missing
from ritmelli.features.transition.on_deck_changed_test import ONE
from ritmelli.features.transition.on_next_changed_test import TWO as OTHER
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.ops.no_burst_test import CHANGED, WAITED, finish
from ritmelli.features.transition.state import TransitionState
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
    ready = resolved(missed.state, Resolved(asked, "memory:two")).state
    assert ready[TransitionState].stage == "planning"
    waiting = start.put(replace(FINDING, burst="asked"))
    fallback = audio_missing(waiting, MISSING)
    assert fallback == Outcome(waiting.put(streamed), (asked,))
    assert finish(waiting, fallback.state) == waited(fallback.state, WAITED)
    assert finish(fallback.state) == Outcome(missed.state)
    assert audio_missing(finish(waiting).state, MISSING) == missed
    changed = start.put(replace(FINDING, burst="changed"))
    library = LibraryState(shelf=(replace(RECORD, youtube_id=None),))
    for state in (changed, changed.put(library)):
        assert audio_missing(state, MISSING) == Outcome(state.put(CHANGED))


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
    moved = PLAYING.put(QueueState((OTHER, HEAD)))
    for burst in ("asked", None):
        due = moved.put(replace(CHANGED, burst=burst))
        start = moved.put(replace(FINDING, burst=burst))
        assert audio_missing(start, MISSING) == Outcome(due)
