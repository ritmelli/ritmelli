from ritmelli.audio import run
from ritmelli.audio.effects import (
    AdoptDeck,
    ArmTransition,
    DeckEnded,
    DeckFed,
    DeckStarted,
    DeckStarved,
    GainAimed,
    LoadDeck,
    LoudnessMeasured,
    PrepareTransition,
    SwapStream,
)
from ritmelli.audio.feeder import Feed
from ritmelli.audio.messages import (
    Ended,
    Failed,
    Fed,
    HandedOver,
    Measured,
    Started,
    Starved,
)
from ritmelli.audio.run_test import A, B, attached
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.transition.planner import VOLUME, Planned

STREAM = LoadDeck("https://a", 0.0, False, None, "youtube:a")


def test_the_adopted_load_ends_and_is_measured_with_the_adopt_until_a_load() -> None:
    _, posted = attached()
    run.load_deck(A, posted.append)
    run.on_event(Starved(token=1, frame=480))
    run.adopt_deck(adopt := AdoptDeck(), posted.append)
    run.on_event(Measured(token=1, lufs=-14.0, whole=True))
    run.on_event(Fed(token=1))
    run.on_event(Ended(token=1, frame=960, seconds=2.0))
    run.load_deck(B, posted.append)
    for late in (Fed(1), Starved(1, 1440), Ended(1, 1440, 3.0)):
        run.on_event(late)
    measured, ended = LoudnessMeasured(adopt, -14.0), DeckEnded(adopt, 960, 2.0)
    assert posted == [DeckStarved(A), measured, DeckFed(adopt), ended]


def test_the_adopted_load_lets_out_no_start_and_no_failure() -> None:
    _, posted = attached()
    run.load_deck(A, posted.append)
    run.adopt_deck(AdoptDeck(), posted.append)
    run.on_event(Started(token=1, frame=480, seconds=0.0))
    run.on_event(Failed(token=1, reason="late"))
    assert posted == []


def test_the_measure_of_a_file_after_the_whole_one_of_its_stream_is_posted() -> None:
    sound, posted = attached()
    run.load_deck(STREAM, posted.append)
    run.on_event(Started(1, 0, 0.0))
    run.swap_stream(SwapStream("a.webm", None), posted.append)
    run.on_event(Measured(1, -14.0, True))
    sound.asked[0][1](-9.0)
    assert posted == [
        DeckStarted(STREAM, 0, 0.0),
        LoudnessMeasured(STREAM, -14.0),
        GainAimed(STREAM, 3.0),
        LoudnessMeasured(STREAM, -9.0),
        GainAimed(STREAM, -2.0),
    ]


def test_a_plan_asked_before_the_adopt_takes_the_measure_of_the_deck_on_air() -> None:
    sound, posted = attached()
    run.load_deck(A, posted.append)
    run.prepare_transition(PrepareTransition(B, None), posted.append)
    sound.asked[0][1](-20.0)
    sound.asked[1][1](-14.0)
    sound.dones[0](Planned(900, 850, 700, 7.0, 3.0, VOLUME, 60.0))
    run.arm_transition(ArmTransition("q1"), posted.append)
    run.on_event(HandedOver(token=2, frame=48000, seconds=7.0, out_seconds=58.5))
    following = LoadDeck("c.webm", 0.0, False, -12.0)
    run.prepare_transition(PrepareTransition(following, None), posted.append)
    planned = (Feed(3, "c.webm", 0.0, False, False), (-14.0, -12.0))
    assert sound.calls[-1] == planned


def test_a_record_back_before_its_killed_measure_answers_is_measured_again() -> None:
    sound, posted = attached()
    a = LoadDeck("a.webm", 0.0, False, None, "youtube:a")
    b = LoadDeck("b.webm", 0.0, False, None, "youtube:b")
    c = LoadDeck("c.webm", 0.0, False, None)
    loud = LoadDeck("c.webm", 0.0, False, -12.0)
    for load in (a, b, c, a):
        run.load_deck(load, posted.append)
    dict(sound.asked)["a.webm"](None)
    run.prepare_transition(PrepareTransition(loud, None), posted.append)
    dict(sound.asked)["c.webm"](None)
    run.prepare_transition(PrepareTransition(b, None), posted.append)
    for load, lufs in ((a, None), (b, None), (b, -20.0)):
        dict(sound.asked)[load.stream](lufs)
    for load in (c, a, loud):
        run.load_deck(load, posted.append)
    run.prepare_transition(PrepareTransition(a, None), posted.append)
    dict(sound.asked)["c.webm"](None)
    run.load_deck(a, posted.append)
    for lufs in (None, -14.0):
        dict(sound.asked)["a.webm"](lufs)
    streams = [stream for stream, _ in sound.asked]
    measured = [load.stream for load in (a, b, c, a, b, c, a, a)]
    remembered = {"youtube:b": -20.0, "youtube:a": -14.0}
    assert (streams, sound.remembered) == (measured, remembered)
