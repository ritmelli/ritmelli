from ritmelli.audio.effects import SilenceQuickSounds, StopDeck
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.playback.state import Anchor, PlaybackState, QuickSound, Track
from ritmelli.features.queue.state import QueueState, Waiting
from ritmelli.kernel import Message, State

STOP = (
    StopDeck(lane="deck.load"),
    SilenceQuickSounds(lane="quick.find"),
    SilenceQuickSounds(lane="queue.again"),
)


def test_stopped_empties_the_deck_but_its_next_play_uncounts_the_track_and_silences_quick_sounds() -> (
    None
):
    full = PlaybackState(
        track=Track("mock:one", "One"),
        status="playing",
        error=Message("queue.play_failed", {"title": "Two"}, "Could not play Two."),
        repeat=True,
        anchor=Anchor(7, 30.0),
        on_top=(QuickSound("shelf:r1", "Horn", 0),),
        gain_db=-3.0,
        starting=True,
        next_play=1,
    )
    waits = State().put(QueueState(waiting=Waiting(Track("mock:one", "One"), 0.0)))
    assert stopped(waits)[0][QueueState] == QueueState()
    counted = AutoplayState(settled=True, counted="mock:one")
    left = State().put(PlaybackState(next_play=1)).put(AutoplayState(settled=True))
    start = State().put(full).put(counted)
    assert stopped(start) == (left, STOP)
    waiting = start.put(QueueState(stopped_empty=True))
    assert stopped(waiting) == (left.put(QueueState()), STOP)
    asking = State().put(PlaybackState()).put(AutoplayState(asking_similar=True))
    waiting = asking.put(QueueState(stopped_empty=True))
    assert stopped(waiting) == (asking.put(QueueState()), STOP)
