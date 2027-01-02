from dataclasses import replace

import pytest

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_audio_missing import audio_missing
from ritmelli.features.transition.on_deck_changed_test import ONE
from ritmelli.features.transition.on_next_changed_test import TWO as OTHER
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolve_failed_again_test import OFFLINE
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage.effects import AudioMissing, FindAudio

MISSING = AudioMissing(FindAudio("R2", lane="transition.next"))
RECORD = Record("R2", "Two", 180.0, "AbcdefghijK", None, None, "2026-01-01")
LINKED = replace(RECORD, youtube_id="two~1", link="https://a.example/two")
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


def test_the_next_song_with_a_link_asks_for_it_twice_and_stays_in_the_queue() -> None:
    start = PLAYING.put(LibraryState(shelf=(LINKED,))).put(FINDING)
    start = start.put(QueueState(items=(HEAD, OTHER)))
    asked = Resolve(f"youtube:{LINKED.link}", lane="transition.next")
    assert audio_missing(start, MISSING) == Outcome(start, effects=(asked,))
    again = replace(asked, attempt=2, until=15.0)
    tried = replace(OFFLINE, of=asked, again=again)
    assert resolve_failed(start, tried) == Outcome(start, reply_on=again)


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
