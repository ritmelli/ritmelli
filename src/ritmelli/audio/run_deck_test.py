from ritmelli.audio import run
from ritmelli.audio.effects import (
    PREPARED,
    ArmTransition,
    DeckFailed,
    DeckMoved,
    DeckPaused,
    DeckResumed,
    DeckStarted,
    LoadDeck,
    PauseDeck,
    PositionRead,
    PrepareTransition,
    ReadPosition,
    RepeatDeck,
    ResumeDeck,
    SeekDeck,
    StopDeck,
)
from ritmelli.audio.feeder import Feed
from ritmelli.audio.messages import (
    Continue,
    Continued,
    DeckGain,
    HandedOver,
    Held,
    Hold,
    Jump,
    Load,
    Loop,
    Moved,
    Started,
    Unload,
)
from ritmelli.audio.run_test import NOW, A, B, attached
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.transition.planner import VOLUME, Planned
from ritmelli.kernel import Event


def ofs(events: list[Event]) -> list[int]:
    return [id(vars(event)["of"]) for event in events]


def test_pause_resume_and_seek_take_a_token_each_and_post_the_answer_of_it() -> None:
    sound, posted = attached()
    pause, resume, seek = PauseDeck(), ResumeDeck(), SeekDeck(30.0)
    run.load_deck(A, posted.append)
    run.pause_deck(pause, posted.append)
    run.resume_deck(resume, posted.append)
    run.seek_deck(seek, posted.append)
    run.on_event(Moved(token=4, frame=1440, seconds=30.0))
    run.on_event(Continued(token=3, frame=960, seconds=1.5))
    run.on_event(Held(token=2, frame=480, seconds=1.5))
    assert sound.calls[3:] == [
        Hold(token=2, deck=0),
        Continue(token=3, deck=0),
        Feed(generation=2, stream="a.webm", seconds=30.0, measure=False, repeat=True),
        Jump(token=4, deck=0, generation=2, seconds=30.0),
    ]
    assert posted == [
        DeckMoved(seek, 1440, 30.0),
        DeckResumed(resume, 960, 1.5),
        DeckPaused(pause, 480, 1.5),
    ]
    assert ofs(posted) == [id(seek), id(resume), id(pause)]


def test_repeat_deck_reaches_the_sound_and_the_next_seek_from_each_state() -> None:
    sound, posted = attached()
    run.repeat_deck(RepeatDeck(True), posted.append)
    run.load_deck(B, posted.append)
    for on in (False, True, True, False):
        run.repeat_deck(RepeatDeck(on), posted.append)
        run.seek_deck(SeekDeck(2.0), posted.append)
    said = [call for call in sound.calls if isinstance(call, str)]
    fed = [
        (call.seconds, call.repeat) for call in sound.calls if isinstance(call, Feed)
    ]
    assert said == [
        "repeat True",
        "repeat False",
        "repeat True",
        "repeat True",
        "repeat False",
    ]
    assert fed == [(0.0, False), (2.0, False), (2.0, True), (2.0, True), (2.0, False)]


def test_read_position_says_the_second_of_the_meter_only_with_a_track_on() -> None:
    sound, posted = attached()
    first, second, third, last = map(ReadPosition, ("a", "save:a", "b", "c"))
    run.read_position(first, posted.append)
    run.load_deck(B, posted.append)
    run.read_position(second, posted.append)
    sound.now = None
    run.read_position(third, posted.append)
    sound.now = NOW
    run.stop_deck(StopDeck(), posted.append)
    run.read_position(last, posted.append)
    assert posted == [
        PositionRead(first, 0.0),
        PositionRead(second, 1.5),
        PositionRead(third, 0.0),
        PositionRead(last, 0.0),
    ]
    assert ofs(posted) == [id(first), id(second), id(third), id(last)]


def test_with_deck_1_on_air_each_executor_reaches_deck_1_and_its_feeder() -> None:
    sound, posted = attached()
    following = LoadDeck("c.webm", 0.0, False, -14.0)
    run.prepare_transition(PrepareTransition(following), posted.append)
    sound.dones[0](Planned(900, 850, 700, 7.0, 3.0, VOLUME, 60.0))
    run.arm_transition(ArmTransition("q1"), posted.append)
    run.on_event(HandedOver(token=1, frame=0, seconds=0.0, out_seconds=0.0))
    run.load_deck(LoadDeck("a.webm", 0.0, False, -20.0), posted.append)
    run.pause_deck(PauseDeck(), posted.append)
    run.resume_deck(ResumeDeck(), posted.append)
    run.seek_deck(SeekDeck(30.0), posted.append)
    run.repeat_deck(RepeatDeck(True), posted.append)
    run.stop_deck(StopDeck(), posted.append)
    assert sound.calls[2:] == [
        Feed(generation=2, stream="a.webm", seconds=0.0, measure=False, repeat=False),
        Load(token=3, deck=1, generation=2, seconds=0.0),
        Loop(on=False),
        DeckGain(deck=1, db=9.0),
        Hold(token=4, deck=1),
        Continue(token=5, deck=1),
        Feed(generation=3, stream="a.webm", seconds=30.0, measure=False, repeat=False),
        Jump(token=6, deck=1, generation=3, seconds=30.0),
        "repeat True",
        "halt",
        Unload(token=7, deck=1),
    ]
    assert sound.decks == [1, 1, 1, 1]


def test_a_prepared_load_plays_the_next_deck_only_when_the_sound_holds_it() -> None:
    sound, posted = attached()
    quiet, loud, late = (
        LoadDeck(PREPARED, 0.0, False, lufs, tag, lane="deck.load")
        for lufs, tag in ((None, "a"), (-20.0, "b"), (None, "c"))
    )
    stream = LoadDeck("https://b", 0.0, False, None, "youtube:b")
    run.load_deck(LoadDeck("https://a", 0.0, False, None), posted.append)
    run.load_deck(late, posted.append)
    run.prepare_transition(PrepareTransition(stream), posted.append)
    del sound.calls[:]
    run.load_deck(quiet, posted.append)
    run.on_event(Started(token=2, frame=480, seconds=0.0))
    louder = LoadDeck("c.webm", 0.0, False, -20.0, retry_before=95.0)
    run.prepare_transition(PrepareTransition(louder), posted.append)
    run.load_deck(loud, posted.append)
    sound.holds = False
    run.load_deck(late, posted.append)
    run.seek_deck(SeekDeck(30.0), posted.append)
    assert sound.calls == [
        ("prepared", 1, 2),
        Load(token=2, deck=1, generation=2, seconds=0.0),
        Loop(on=False),
        (Feed(3, "c.webm", 0.0, False, False, retry_before=95.0), (None, -20.0)),
        ("prepared", 0, 3),
        Load(token=3, deck=0, generation=3, seconds=0.0),
        Loop(on=False),
        DeckGain(deck=0, db=9.0),
        ("prepared", 1, 3),
        Feed(4, "c.webm", 30.0, False, False, retry_before=95.0),
        Jump(token=4, deck=0, generation=4, seconds=30.0),
    ]
    refused = DeckFailed(late, "no audio of the next track was read")
    assert posted == [refused, DeckStarted(quiet, 480, 0.0), refused]
    assert sound.asked == []
