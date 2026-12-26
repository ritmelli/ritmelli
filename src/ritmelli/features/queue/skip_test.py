from dataclasses import replace

from ritmelli.audio.effects import ReadPosition
from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.ops.stopped_test import STOP
from ritmelli.features.playback.state import Anchor, PlaybackState, QuickSound, Track
from ritmelli.features.queue.skip import Skip, Stopped
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Message, Outcome, Rejected, State
from ritmelli.sources.effects import Hit, Resolve, Similar
from ritmelli.testing import run

MOVED = (DeckChanged(moved=True),)
SIMILAR = Similar(Hit("mock:two", "Two", 180.0, None, None), "song")


def test_the_first_entry_loads_with_repeat_off_and_the_track_goes_to_history() -> None:
    zero = Track("mock:zero", "Zero")
    q1, q2 = Entry("q1", "mock:one", "One"), Entry("q2", "mock:two", "Two")
    deck = PlaybackState(track=zero, status="playing", repeat=True)
    start = State().put(QueueState(items=(q1, q2))).put(deck)
    assert run(start, Skip()) == Outcome(
        State()
        .put(QueueState(items=(q2,), history=(zero,)))
        .put(
            PlaybackState(
                Track("mock:one", "One"),
                "loading",
                anchor=Anchor(0, 0.0),
                starting=True,
            )
        ),
        effects=(ReadPosition("save:mock:zero"),),
        events=MOVED,
        reply_on=Resolve("mock:one", lane="deck.load"),
    )


def test_an_empty_queue_stops_the_deck_and_a_second_or_late_skip_refuses() -> None:
    zero = Track("mock:zero", "Zero")
    loading = PlaybackState(zero, "loading", repeat=True, starting=True)
    off = AutoplayState(on=False, found=(SIMILAR,), asking_similar=True)
    stop = run(State().put(loading).put(off), Skip())
    assert stop == Outcome(
        State().put(QueueState(history=(zero,))).put(PlaybackState()).put(off),
        effects=STOP,
        events=MOVED,
        result=Stopped(stopped=True),
    )
    assert run(stop.state, Skip()) == Outcome(
        stop.state, rejected=Rejected("queue.empty")
    )
    playing = State().put(PlaybackState(zero, "playing"))
    waiting = run(playing, Skip())
    left = QueueState(history=(zero,), stopped_empty=True)
    assert waiting == Outcome(
        State().put(left).put(PlaybackState()).put(AutoplayState()),
        effects=(ReadPosition("save:mock:zero"), *STOP),
        events=(*MOVED, SimilarAsked()),
        result=Stopped(stopped=True),
    )
    similar = replace(zero, similar=True)
    ended = State().put(PlaybackState(similar, "ended", repeat=True))
    after = waiting.state.put(replace(left, history=(similar,)))
    assert run(ended, Skip()) == replace(waiting, state=after, effects=STOP)
    assert run(waiting.state, Skip()) == Outcome(
        waiting.state, rejected=Rejected("queue.empty")
    )
    asking = waiting.state.put(AutoplayState(asking_similar=True))
    assert run(asking, Skip()) == Outcome(asking, result=Stopped(stopped=True))
    idle = asking.put(replace(left, stopped_empty=False))
    assert run(idle, Skip()) == Outcome(idle, rejected=Rejected("queue.empty"))
    starved = State().put(PlaybackState(zero, "loading"))
    assert run(starved, Skip()) == run(playing, Skip())
    late = playing.put(WindowState(closing=True))
    assert run(late, Skip()) == Outcome(late, rejected=Rejected("queue.closing"))
    late = late.put(loading)
    assert run(late, Skip()) == Outcome(late, rejected=Rejected("queue.closing"))


def test_a_skip_forgets_a_dropped_stream_and_a_second_one_keeps_what_loads() -> None:
    dropped = Track("youtube:aaaaaaaaaaa", "Dropped", 300.0)
    q1 = Entry("q1", "mock:one", "One")
    queue = QueueState(items=(q1,), retrying=dropped.ref, retries=1)
    deck = PlaybackState(dropped, "loading", anchor=Anchor(0, 200.0), starting=True)
    one = Track("mock:one", "One")
    loading = PlaybackState(one, "loading", anchor=Anchor(0, 0.0), starting=True)
    left = QueueState(history=(dropped,), played=(dropped.ref,))
    first = run(State().put(queue).put(deck), Skip())
    assert first == Outcome(
        State().put(left).put(loading),
        events=MOVED,
        reply_on=Resolve("mock:one", lane="deck.load"),
    )
    kept = Stopped(stopped=False)
    assert run(first.state, Skip()) == Outcome(first.state, result=kept)
    shelf = replace(loading, track=Track("shelf:r1", "Shelf"), status="paused")
    paused = first.state.put(shelf)
    assert run(paused, Skip()) == Outcome(paused, result=kept)
    ref = "youtube:bbbbbbbbbbb"
    far = PlaybackState(
        Track(ref, "Far", 300.0, similar=True),
        "loading",
        error=Message("queue.play_failed", {"title": "Two"}, "Could not play Two."),
        repeat=True,
        anchor=Anchor(0, 42.0),
        on_top=(QuickSound("mock:horn", "Horn", 0),),
        starting=True,
        load_sent=True,
    )
    saving = Download(ref, "download", "Far", "running", 0.5, None, None, True, 0.0)
    filling = AutoplayState(found=(SIMILAR,), found_of=ref, asking_similar=True)
    sent = State().put(QueueState(shuffle=True)).put(far).put(filling)
    sent = sent.put(LibraryState(downloads=(saving,)))
    assert run(sent, Skip()) == Outcome(sent, result=kept)
    more = first.state.put(replace(left, items=(Entry("q2", "mock:two", "Two"),)))
    assert run(more, Skip()).reply_on == Resolve("mock:two", lane="deck.load")
    alone = replace(queue, items=())
    gone = run(State().put(alone).put(deck), Skip())
    assert gone.result == Stopped(stopped=True)
    left = replace(left, retrying=dropped.ref, retries=1, stopped_empty=True)
    assert gone.state[QueueState] == left
    assert gone.events == (*MOVED, SimilarAsked())
