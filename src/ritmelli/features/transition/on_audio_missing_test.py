from dataclasses import replace

import pytest

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.as_stream import stream_ref
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.track_video_test import GOT, LINKED
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_audio_missing import audio_missing
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import ONE
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_next_changed_test import TWO as OTHER
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_resolved_link_test import arm_link
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.state import DeckChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.storage.effects import AudioMissing, FindAudio

MISSING = AudioMissing(FindAudio("R2", lane="transition.next"))
RECORD = Record("R2", "Two", 180.0, "AbcdefghijK", None, None, "2026-01-01")
VIDEO = "youtube:AbcdefghijK"
HEAD = Entry("q5", "shelf:R2", "Mine", 181.0)
BROUGHT = replace(GOT, record_id=RECORD.id)
STORED = replace(RECORD, youtube_id=LINKED.youtube_id)
LOOKUP = Resolve(BROUGHT.id, lane="transition.next")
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
    assert resolved(start, Resolved(asked, "early")) == Outcome(start)
    missed = audio_missing(start, MISSING)
    assert missed == Outcome(start.put(streamed), effects=(asked,))
    ready = resolved(missed.state, Resolved(asked, "memory:two")).state
    assert ready[TransitionState].stage == "planning"


def test_a_missing_file_of_a_song_that_is_no_longer_next_changes_nothing() -> None:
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
        assert audio_missing(start, MISSING) == Outcome(start)


def test_a_prepared_link_survives_a_failed_save_and_deletion_on_air() -> None:
    for job in (None, BROUGHT.id):
        entry = replace(HEAD, ref=BROUGHT.id, job=job)
        direct = PLAYING.put(QueueState((entry,))).put(FINDING)
        assert find_next(direct) == Outcome(direct, effects=(LOOKUP,))
    start = PLAYING.put(QueueState((HEAD,))).put(LibraryState((STORED,), (BROUGHT,)))
    find = find_next(start)
    assert find.effects == (MISSING.of,)
    due = TransitionState(stage="due")
    reopened = find.state.put(LibraryState((STORED,)))
    assert audio_missing(reopened, MISSING) == Outcome(reopened.put(due))
    assert resolved(find.state, Resolved(LOOKUP, "early")) == Outcome(find.state)
    asked = audio_missing(find.state, MISSING)
    assert asked.effects == (LOOKUP,)
    failed = resolve_failed(asked.state, ResolveFailed(LOOKUP, "failed"))
    assert failed == Outcome(asked.state.put(due))
    assert resolved(asked.state, Resolved(LOOKUP, "b", "1234567891")) == failed
    moved = asked.state.put(LibraryState((STORED,), (replace(BROUGHT, record_id="b"),)))
    assert resolved(moved, Resolved(LOOKUP, "b")).state == moved.put(due)
    armed, hand = arm_link(asked.state, Resolved(LOOKUP, "a", STORED.youtube_id))
    assert armed[QueueState].items[0].ref == HEAD.ref
    assert find_next(armed).state[QueueState].items == (HEAD,)
    lost = replace(BROUGHT, status="error", record_id=None)
    air = deck_handed_over(armed.put(LibraryState((STORED,), (lost,))), hand).state
    assert deck_changed(air, DeckChanged(moved=False)) == Outcome(air)
    stream = air[PlaybackState].track
    assert stream and (stream.ref, stream.video) == (BROUGHT.id, STORED.youtube_id)
    past = retire(air)[0][QueueState].history[-1]
    assert past.ref == HEAD.ref and stream_ref(air, past.ref, past.video) == BROUGHT.id
    gone = deck_handed_over(armed, hand).state.put(LibraryState())
    assert retire(gone)[0][QueueState].history[-1] == stream
