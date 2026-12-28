from dataclasses import replace

import pytest

from ritmelli.audio.effects import (
    ArmTransition,
    DeckHandedOver,
    PrepareTransition,
    TransitionPlanned,
)
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.as_stream import as_stream
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.track_video_test import GOT, LINKED
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_audio_missing import audio_missing
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import ONE, PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_next_changed_test import TWO as OTHER
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_transition_planned import transition_planned
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.state import DeckChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.storage.effects import AudioMissing, FindAudio

MISSING = AudioMissing(FindAudio("R2", lane="transition.next"))
RECORD = Record("R2", "Two", 180.0, "AbcdefghijK", None, None, "2026-01-01")
VIDEO = "youtube:AbcdefghijK"
HEAD = Entry("q5", "shelf:R2", "Mine", 181.0)
LINKED_HEAD = replace(HEAD, ref=f"shelf:{LINKED.id}")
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


def test_the_next_song_needs_its_download_link_when_only_a_storage_id_remains() -> None:
    missing = AudioMissing(FindAudio(LINKED.id, lane="transition.next"))
    queued = PLAYING.put(QueueState(items=(LINKED_HEAD,))).put(FINDING)
    reopened = queued.put(LibraryState((LINKED,)))
    due = TransitionState(stage="due")
    assert audio_missing(reopened, missing) == Outcome(reopened.put(due))
    linked = queued.put(LibraryState((LINKED,), (GOT,)))
    asked = Resolve(GOT.id, lane="transition.next")
    missed = audio_missing(linked, missing)
    failed = resolve_failed(missed.state, ResolveFailed(asked, "failed"))
    assert failed == Outcome(missed.state.put(due))
    assert missed.effects == (asked,)
    assert resolved(missed.state, Resolved(asked, "b", "1234567891")) == failed
    moved = missed.state.put(LibraryState((LINKED,), (replace(GOT, record_id="b"),)))
    assert resolved(moved, Resolved(asked, "b")).state == moved.put(due)
    ready = resolved(missed.state, Resolved(asked, "memory:three")).state
    assert ready[TransitionState].stage == "planning"
    assert resolved(linked, Resolved(asked, "early")) == Outcome(linked)
    direct = queued.put(QueueState((replace(LINKED_HEAD, ref=GOT.id, job=GOT.id),)))
    assert find_next(direct) == Outcome(direct, effects=(asked,))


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
    start = PLAYING.put(QueueState((LINKED_HEAD,))).put(LibraryState((LINKED,), (GOT,)))
    find = find_next(start)
    missing = FindAudio(LINKED.id, lane="transition.next")
    assert find.effects == (missing,)
    asked = audio_missing(find.state, AudioMissing(missing))
    lookup = Resolve(GOT.id, lane="transition.next")
    prepared = resolved(asked.state, Resolved(lookup, "a", LINKED.youtube_id))
    (plan,) = [e for e in prepared.effects if isinstance(e, PrepareTransition)]
    armed = transition_planned(prepared.state, TransitionPlanned(plan, PLAN))
    (arm,) = [e for e in armed.effects if isinstance(e, ArmTransition)]
    assert armed.state[QueueState].items[0].ref == LINKED_HEAD.ref
    assert find_next(armed.state).state[QueueState].items == (LINKED_HEAD,)
    hand = DeckHandedOver(arm, 9, 0.5, 195.0)
    failed = replace(GOT, status="error", record_id=None)
    lost = armed.state.put(LibraryState((LINKED,), (failed,)))
    air = deck_handed_over(lost, hand).state
    assert deck_changed(air, DeckChanged(moved=False)) == Outcome(air)
    stream = air[PlaybackState].track
    assert stream and (stream.ref, stream.video) == (GOT.id, LINKED.youtube_id)
    saved = retire(air)[0][QueueState].history[-1]
    replay = as_stream(air, saved)
    assert saved.ref == LINKED_HEAD.ref and replay and replay.ref == GOT.id
    gone = deck_handed_over(armed.state, hand).state.put(LibraryState())
    assert retire(gone)[0][QueueState].history[-1] == stream
