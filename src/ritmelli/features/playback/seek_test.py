from dataclasses import replace

from ritmelli.audio.effects import SeekDeck
from ritmelli.features.playback.seek import Seek
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.transition.ops.no_burst import no_burst
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.testing import run, sent

ONE = Track("mock:one", "One", 100.0)


def test_the_example_seeks_the_playing_deck_and_its_anchor_waits_for_the_deck() -> None:
    playing = State().put(PlaybackState(ONE, "playing", anchor=Anchor(9, 12.0)))
    example = sent(Seek)
    assert run(playing, example) == Outcome(playing, effects=(SeekDeck(30.0),))
    burst = playing.put(TransitionState(stage="finding", qid="q2", burst="changed"))
    assert run(burst, example).state == no_burst(burst) != burst


def test_a_paused_deck_stays_paused_cut_at_its_end_and_an_ended_one_plays() -> None:
    paused = State().put(PlaybackState(ONE, "paused"))
    assert run(paused, Seek(150.0)) == Outcome(paused, effects=(SeekDeck(99.95),))
    assert run(PlaybackState(ONE, "ended"), Seek(20.0)) == Outcome(
        State().put(PlaybackState(ONE, "playing")), effects=(SeekDeck(20.0),)
    )


def test_an_empty_deck_refuses_and_one_that_still_loads_keeps_the_cut_second() -> None:
    loading = PlaybackState(ONE, "loading", anchor=Anchor(0, 0.0), starting=True)
    assert run(State(), Seek(30.0)) == Outcome(
        State(), rejected=Rejected("playback.nothing_on_deck")
    )
    assert run(loading, Seek(150.0)) == Outcome(
        State().put(replace(loading, anchor=Anchor(0, 99.95)))
    )
    sent_load = replace(loading, load_sent=True)
    assert run(sent_load, Seek(150.0)) == Outcome(
        State().put(replace(sent_load, anchor=Anchor(0, 99.95))),
        effects=(SeekDeck(99.95),),
    )
