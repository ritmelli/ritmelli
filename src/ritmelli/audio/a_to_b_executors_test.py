from dataclasses import replace

import pytest

from ritmelli.audio import run
from ritmelli.audio.effects import (
    AdoptDeck,
    ArmTransition,
    DeckHandedOver,
    DropTransition,
    GainAimed,
    LoadDeck,
    MarkDeck,
    PrepareTransition,
    SeekDeck,
    StopDeck,
    TransitionEnded,
    TransitionFailed,
    TransitionMissed,
    TransitionPlanned,
)
from ritmelli.audio.feeder import Feed
from ritmelli.audio.loudness.meter import gain_db
from ritmelli.audio.messages import (
    AudioEvent,
    Ended,
    HandedOver,
    Jump,
    Measured,
    NotifyAt,
    SpliceDone,
    StartTransition,
    TransitionLate,
)
from ritmelli.audio.run_test import Recorded, attached
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.transition.planner import VOLUME, Planned
from ritmelli.kernel import Event

A = LoadDeck("a.webm", 0.0, False, -14.0)
B = LoadDeck("https://b", 0.0, False, None)
SHELF_B = LoadDeck("b.webm", 0.0, False, -17.0)
C = LoadDeck("c.webm", 0.0, False, None)
PLANNED = Planned(900, 850, 700, 7.0, -3.0, VOLUME, 59.9)
HANDED = HandedOver(token=2, frame=48000, seconds=7.0, out_seconds=58.5)


def armed_with(load: LoadDeck) -> tuple[Recorded, list[Event], ArmTransition]:
    sound, posted = attached()
    run.load_deck(A, posted.append)
    run.prepare_transition(PrepareTransition(load, None), posted.append)
    sound.dones[-1](PLANNED)
    run.arm_transition(arm := ArmTransition("q1"), posted.append)
    posted.clear()
    sound.calls.clear()
    return sound, posted, arm


def test_the_next_track_is_fed_and_planned_then_armed_from_the_deck_on_air() -> None:
    sound, posted = attached()
    run.load_deck(A, posted.append)
    run.prepare_transition(prepare := PrepareTransition(B, 295.0), posted.append)
    sound.dones[-1](PLANNED)
    run.arm_transition(ArmTransition("q1"), posted.append)
    assert sound.calls[4:] == [
        (Feed(2, "https://b", 0.0, True, False), (-14.0, None)),
        StartTransition(
            token=2,
            out_deck=0,
            in_deck=1,
            in_token=3,
            in_generation=2,
            in_from_block=700,
            in_seconds=7.0,
            in_db=-3.0,
            at_block=900,
            latest_block=850,
            splice_generation=2,
        ),
    ]
    assert posted == [TransitionPlanned(prepare, VOLUME)]
    assert sound.dropped_before == [295.0]


def test_with_no_track_on_air_no_lufs_goes_out_and_a_refused_plan_lets_go() -> None:
    sound, posted = attached()
    run.arm_transition(ArmTransition("q0"), posted.append)
    run.prepare_transition(PrepareTransition(C, None), posted.append)
    sound.asked[0][1](None)
    run.drop_transition(DropTransition(), posted.append)
    sound.dones[0](PLANNED)
    run.arm_transition(ArmTransition("q0"), posted.append)
    assert not posted and sound.calls[-1] == "drop"
    run.load_deck(A, posted.append)
    run.stop_deck(StopDeck(), posted.append)
    run.prepare_transition(prepare := PrepareTransition(SHELF_B, None), posted.append)
    sound.dones[-1](replace(VOLUME, reason="short_start"))
    sound.dones[-1](PLANNED)
    assert sound.calls[0] == (Feed(1, "c.webm", 0.0, False, False), (None, None))
    assert sound.calls[-2:] == [
        (Feed(3, "b.webm", 0.0, False, False), (None, -17.0)),
        "drop",
    ]
    assert posted == [TransitionFailed(prepare, "short_start")]
    sound, posted = attached()
    run.load_deck(B, posted.append)
    prepare = PrepareTransition(SHELF_B, 135.0, lane="transition.plan")
    run.prepare_transition(prepare, posted.append)
    run.drop_transition(DropTransition(), posted.append)
    run.load_deck(replace(B, start=60.5), posted.append)
    run.prepare_transition(prepare, posted.append)
    sound.dones[0](replace(VOLUME, reason="no_end"))
    sound.dones[-1](PLANNED)
    assert sound.calls.count("drop") == 1
    assert posted == [TransitionPlanned(prepare, VOLUME)]


@pytest.mark.parametrize(
    ("answer", "handed"), [(HANDED, True), (SpliceDone(2, 48000, 7.0, False), False)]
)
def test_a_drop_keeps_the_armed_transition_for_the_answer_of_the_sound(
    answer: AudioEvent, handed: bool
) -> None:
    sound, posted, arm = armed_with(B)
    run.drop_transition(DropTransition(), posted.append)
    run.on_event(answer)
    ended = [TransitionEnded(arm, 48000, 7.0, False)]
    on_air = [DeckHandedOver(arm, 48000, 7.0, 58.5, 59.9), GainAimed(B, -3.0)]
    assert (sound.calls, posted) == (["drop"], on_air if handed else ended)


def test_the_handover_puts_the_next_track_on_air_for_the_owner() -> None:
    sound, posted, arm = armed_with(B)
    run.on_event(HANDED)
    run.on_event(Ended(token=1, frame=48480, seconds=60.0))
    run.on_event(Measured(token=3, lufs=-11.0, whole=False))
    run.adopt_deck(adopt := AdoptDeck(), posted.append)
    run.mark_deck(MarkDeck(120.0), posted.append)
    run.seek_deck(SeekDeck(30.0), posted.append)
    assert posted == [
        DeckHandedOver(arm, 48000, 7.0, 58.5, 59.9),
        GainAimed(B, -3.0),
        GainAimed(adopt, gain_db(-11.0)),
    ]
    assert sound.decks == [0, 1]
    assert sound.calls == [
        NotifyAt(token=4, deck=1, seconds=120.0),
        Feed(3, "https://b", 30.0, True, False),
        Jump(token=5, deck=1, generation=3, seconds=30.0),
    ]


def test_the_shelf_track_on_air_is_aimed_and_planned_at_its_lufs() -> None:
    sound, posted, arm = armed_with(SHELF_B)
    run.on_event(HANDED)
    run.on_event(SpliceDone(token=2, frame=96000, seconds=15.0, whole=True))
    run.adopt_deck(AdoptDeck(), posted.append)
    run.prepare_transition(prepare := PrepareTransition(C, None), posted.append)
    sound.asked[0][1](None)
    sound.dones[-1](PLANNED)
    run.arm_transition(late := ArmTransition("q2"), posted.append)
    run.on_event(TransitionLate(token=4))
    assert sound.calls == [
        (Feed(3, "c.webm", 0.0, False, False), (-17.0, None)),
        StartTransition(
            token=4,
            out_deck=1,
            in_deck=0,
            in_token=5,
            in_generation=3,
            in_from_block=700,
            in_seconds=7.0,
            in_db=-3.0,
            at_block=900,
            latest_block=850,
            splice_generation=3,
        ),
    ]
    assert posted == [
        DeckHandedOver(arm, 48000, 7.0, 58.5, 59.9),
        GainAimed(SHELF_B, gain_db(-17.0)),
        TransitionEnded(arm, 96000, 15.0, True),
        TransitionPlanned(prepare, VOLUME),
        TransitionMissed(late),
    ]
