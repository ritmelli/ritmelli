import pytest

from ritmelli.audio import run
from ritmelli.audio.effects import (
    AdoptDeck,
    ArmTransition,
    DeckHandedOver,
    DeckStarted,
    DropTransition,
    GainAimed,
    LoadDeck,
    LoudnessMeasured,
    PrepareTransition,
    StopDeck,
)
from ritmelli.audio.feeder import Feed
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import DeckGain, HandedOver, Started
from ritmelli.audio.run_test import attached
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.transition.planner import VOLUME, Planned

A = LoadDeck("a.wav", 0.0, False, None)
C = LoadDeck("c.wav", 0.0, False, None)
D = LoadDeck("d.wav", 0.0, False, None)
MEASURED = LoadDeck("b.wav", 0.0, False, -12.0)


def test_the_measure_of_the_record_on_the_deck_aims_it() -> None:
    sound, posted = attached()
    run.load_deck(A, posted.append)
    run.on_event(Started(1, 0, 0.0))
    sound.calls.clear()
    sound.asked[0][1](-14.0)
    measured = [LoudnessMeasured(A, -14.0), GainAimed(A, 3.0)]
    assert ([s for s, _ in sound.asked], sound.calls) == (["a.wav"], [DeckGain(0, 3.0)])
    assert posted == [DeckStarted(A, 0, 0.0), *measured]


def test_a_file_with_no_loudness_is_measured_once_at_a_time_and_aims_itself() -> None:
    sound, posted = attached()
    run.load_deck(MEASURED, posted.append)
    run.load_deck(LoadDeck("https://a", 0.0, False, None), posted.append)
    run.load_deck(LoadDeck(Growing("partial.webm"), 0.0, False, None), posted.append)
    [partial] = [
        call
        for call in sound.calls
        if isinstance(call, Feed) and isinstance(call.stream, Growing)
    ]
    assert partial.measure
    run.load_deck(A, posted.append)
    run.load_deck(A, posted.append)
    run.load_deck(C, posted.append)
    sound.asked[0][1](-14.0)
    sound.asked[1][1](None)
    run.load_deck(LoadDeck("a.wav", 0.0, False, -16.0), posted.append)
    run.load_deck(C, posted.append)
    run.stop_deck(StopDeck(), posted.append)
    sound.asked[2][1](-20.0)
    assert [stream for stream, _ in sound.asked] == ["a.wav", "c.wav", "c.wav"]
    assert (sound.killed, posted) == (["a.wav", "c.wav"], [])


@pytest.mark.parametrize("kept", [None, -16.0])
def test_the_next_record_is_planned_and_handed_over_at_its_own_loudness(
    kept: float | None,
) -> None:
    sound, posted = attached()
    run.load_deck(C, posted.append)
    run.load_deck(A, posted.append)
    sound.asked[0][1](-14.0)
    following = LoadDeck("c.wav", 0.0, False, kept)
    run.prepare_transition(PrepareTransition(following, None), posted.append)
    waited = len(sound.dones)
    sound.asked[1][1](-20.0)
    sound.dones[0](Planned(900, 850, 700, 7.0, 3.0, VOLUME, 60.0))
    run.arm_transition(arm := ArmTransition("q1", "youtube:c"), posted.append)
    lufs, in_db = (-14.0, 3.0) if kept is None else (kept, 5.0)
    planned = (Feed(3, "c.wav", 0.0, False, False), (-20.0, lufs))
    assert (waited, sound.killed, sound.calls[-2]) == (0, ["c.wav"], planned)
    sound.calls.clear()
    posted.clear()
    run.on_event(HandedOver(token=3, frame=48000, seconds=7.0, out_seconds=58.5))
    run.adopt_deck(adopt := AdoptDeck("youtube:c"), posted.append)
    measured = [LoudnessMeasured(adopt, -14.0), GainAimed(adopt, 3.0)]
    handed = [DeckHandedOver(arm, 48000, 7.0, 58.5, 60.0), GainAimed(following, in_db)]
    aimed = ([DeckGain(1, 3.0)], [*handed, *measured])
    assert (sound.calls, posted) == (aimed if kept is None else ([], handed))


@pytest.mark.parametrize("lufs", [-20.0, None])
def test_the_plan_waits_for_both_measures_unless_dropped(lufs: float | None) -> None:
    sound, posted = attached()
    run.load_deck(A, posted.append)
    run.prepare_transition(PrepareTransition(C, None), posted.append)
    run.drop_transition(DropTransition(), posted.append)
    sound.asked[0][1](-14.0)
    sound.asked[1][1](-16.0)
    run.load_deck(C, posted.append)
    run.prepare_transition(PrepareTransition(D, None), posted.append)
    waited = len(sound.dones)
    sound.asked[2][1](lufs)
    planned = (Feed(3, "d.wav", 0.0, False, False), (-16.0, lufs))
    assert (len(sound.asked), waited, len(sound.dones)) == (3, 0, 1)
    assert (posted, sound.calls[-1]) == ([], planned)
    run.on_event(Started(2, 480, 0.0))
    assert posted == [
        DeckStarted(C, 480, 0.0),
        LoudnessMeasured(C, -16.0),
        GainAimed(C, 5.0),
    ]
