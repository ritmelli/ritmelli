from dataclasses import replace

import pytest

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_audio_missing import audio_missing
from ritmelli.features.transition.on_deck_changed_test import ONE
from ritmelli.features.transition.on_next_changed_test import TWO as OTHER
from ritmelli.features.transition.on_resolved import resolved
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


def test_a_missing_file_of_a_song_that_is_no_longer_next_only_ends_its_lookup() -> None:
    again, swapped = replace(HEAD, qid="q6"), replace(HEAD, ref="youtube:album000001")
    moments = (
        ((again, OTHER), FINDING),
        ((swapped, OTHER), FINDING),
        ((OTHER, HEAD), FINDING),
        ((HEAD, OTHER), replace(FINDING, stage="planning")),
        ((HEAD,), TransitionState(stage="waiting")),
    )
    for items, transition in moments:
        start = PLAYING.put(QueueState(items=items)).put(transition)
        due = start.put(TransitionState(stage="due"))
        left = due if transition == FINDING else start
        assert audio_missing(start, MISSING) == Outcome(left)


def test_the_next_song_is_as_sure_as_its_record_or_as_the_answer_to_its_id() -> None:
    answer = Resolved(Resolve(VIDEO), "memory:two", "AbcdefghijK")
    named = replace(HEAD, video="AbcdefghijK")
    cases = (
        (HEAD, False),
        (replace(named, from_youtube=True), True),
        (replace(named, ref=VIDEO), True),
    )
    for head, told in cases:
        start = PLAYING.put(QueueState(items=(head,))).put(FINDING)
        looked = start if head.ref == VIDEO else audio_missing(start, MISSING).state
        ready = resolved(looked, answer).state
        assert ready[QueueState].items == (replace(head, ref=VIDEO, from_youtube=told),)
