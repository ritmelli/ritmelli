from dataclasses import replace

from ritmelli.audio.effects import LoadDeck, PauseDeck, SilenceQuickSounds, StopDeck
from ritmelli.features.playback.ops.paused import paused
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.state import Anchor, PlaybackState, QuickSound, Track
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Message, Outcome, State
from ritmelli.sources.effects import Resolve, Resolved

ONE = Track("mock:one", "One")
ON_TOP = (QuickSound("shelf:r2", "Two", 0),)
QUIET = SilenceQuickSounds(lane="queue.again")


def test_a_pause_while_a_track_loads_stops_the_old_one_and_not_the_load() -> None:
    start = Anchor(0, 42.0)
    loading = PlaybackState(ONE, "loading", anchor=start, on_top=ON_TOP, starting=True)
    state, effects = paused(State().put(loading))
    held = PlaybackState(ONE, "paused", anchor=start, starting=True)
    stop_old = (StopDeck(), QUIET)
    assert (state[PlaybackState], effects) == (held, stop_old)
    resolved = Resolved(Resolve("mock:one", lane="deck.load"), "memory:mock:one")
    load_deck = LoadDeck(
        "memory:mock:one", 42.0, False, None, paused=True, lane="deck.load"
    )
    assert play_stream(state, resolved) == Outcome(
        state.put(replace(held, load_sent=True)), reply_on=load_deck
    )


def test_a_pause_once_the_load_went_to_the_sound_holds_the_new_track() -> None:
    sent = PlaybackState(ONE, "loading", starting=True, load_sent=True)
    held = State().put(replace(sent, status="paused"))
    assert paused(State().put(sent)) == (held, (PauseDeck(), QUIET))


def test_a_pause_while_a_dropped_track_is_looked_up_keeps_its_stream_on_the_deck() -> (
    None
):
    loading = PlaybackState(ONE, "loading", anchor=Anchor(0, 42.0), starting=True)
    state = State().put(QueueState(retrying=ONE.ref)).put(loading)
    held = state.put(replace(loading, status="paused"))
    assert paused(state) == (held, (PauseDeck(), QUIET))


def test_a_pause_with_nothing_playing_ends_the_wait_to_try_the_next_track() -> None:
    failed = Message("queue.play_failed", {}, "")
    idle = State().put(PlaybackState(error=failed, on_top=ON_TOP))
    left = State().put(PlaybackState(error=failed))
    assert paused(idle) == (left, (QUIET,))
    waiting = idle.put(QueueState(stopped_empty=True))
    assert paused(waiting) == (left.put(QueueState()), (QUIET,))
    waiting = State().put(PlaybackState()).put(QueueState(stopped_empty=True))
    assert paused(waiting) == (waiting.put(QueueState()), (QUIET,))
