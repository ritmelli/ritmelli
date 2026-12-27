import pytest

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_deck_failed_test import MOVED
from ritmelli.features.queue.on_stream_asked import stream_asked
from ritmelli.features.queue.on_waited import waited
from ritmelli.features.queue.state import Entry, QueueState, StreamAsked, Waiting
from ritmelli.kernel import Outcome, State, message
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import Resolve

AGAIN = Wait(30.0, lane="queue.again")
ENDED = Waited(AGAIN, "2026-01-01T00:00:30+00:00")
WHY = {"title": "One", "detail": "offline"}
FAILED = message("ritmelli.features.queue", "queue.play_failed", **WHY)
SILENT = message("ritmelli.features.devices", "devices.silent", name="Headphones")
NEXT = Entry("q1", "youtube:similar0001", "Similar", similar=True, video="similar0001")
QUEUED = State().put(QueueState(items=(NEXT,)))
WENT = Waiting(Track(NEXT.ref, "Similar", similar=True), 0.0, entry=NEXT)


def test_the_deck_goes_on_to_the_first_entry_and_its_error_clears() -> None:
    track = Track(NEXT.ref, "Similar", video="similar0001", similar=True)
    deck = PlaybackState(track, "loading", anchor=Anchor(0, 0.0), starting=True)
    after = State().put(QueueState(waiting=Waiting(track, 0.0, entry=NEXT))).put(deck)
    assert waited(QUEUED.put(PlaybackState(error=FAILED)), ENDED) == Outcome(
        after.put(AutoplayState(last_similar=NEXT.ref)),
        effects=(Resolve(NEXT.ref, lane="deck.load", similar=True),),
        events=MOVED,
    )


def test_a_song_that_waits_is_asked_for_at_its_end_and_once_until_its_answer() -> None:
    song, waiting = WENT.track, Waiting(WENT.track, 30.0, 1)
    start = State().put(PlaybackState(song, "loading")).put(QueueState(waiting=waiting))
    ended = Waited(Wait(2.0, lane="deck.load"), ENDED.at)
    assert waited(start, ended) == Outcome(start, events=(StreamAsked(),))
    asked = QueueState(retrying=song.ref, waiting=waiting)
    resolve = Resolve(song.ref, lane="deck.load", similar=True)
    assert stream_asked(start, StreamAsked()) == Outcome(start.put(asked), (resolve,))
    paused = PlaybackState(song, "paused")
    for each in (asked, QueueState(waiting=WENT), paused, QueueState()):
        assert stream_asked(start.put(each), StreamAsked()) == Outcome(start.put(each))


def test_with_an_empty_queue_it_waits_again_only_with_autoplay_on() -> None:
    on = State().put(PlaybackState(error=FAILED))
    assert waited(on, ENDED) == Outcome(on, effects=(AGAIN,))
    off = on.put(AutoplayState(on=False))
    assert waited(off, ENDED) == Outcome(off)


@pytest.mark.parametrize(
    "deck",
    [
        PlaybackState(),
        PlaybackState(error=SILENT),
        PlaybackState(Track("mock:one", "One"), "playing", FAILED),
    ],
)
def test_a_deck_that_failure_does_not_hold_stays_as_it_is(deck: PlaybackState) -> None:
    start = QUEUED.put(deck)
    assert waited(start, ENDED) == Outcome(start)
