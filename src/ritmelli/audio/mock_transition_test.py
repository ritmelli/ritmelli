from dataclasses import FrozenInstanceError, replace
from typing import get_args, get_type_hints

import pytest

from ritmelli.audio import mock
from ritmelli.audio.effects import (
    ArmTransition,
    DeckHandedOver,
    DropTransition,
    Grid,
    LoadDeck,
    Plan,
    PrepareTransition,
    TransitionEnded,
    TransitionFailed,
    TransitionMissed,
    TransitionPlanned,
)
from ritmelli.kernel import Event

GRID = Grid(bpm=120.0, period=0.5, phase=0.0, start=0.0, end=20.0)
FADE = Plan(
    beat=False,
    at=0.0,
    start=0.0,
    cross=0.0,
    speed=1.0,
    held=0.0,
    ramp=0.0,
    lift=0.0,
    fade_out=6.0,
    fade_in=6.0,
    hold_out=0.0,
    in_level=1.0,
    full_at=6.0,
    bass=None,
    grid_out=None,
    grid_in=None,
    reason=None,
)


def asked(stream: str) -> PrepareTransition:
    return PrepareTransition(LoadDeck(stream, 0.0, False, None), None)


def test_the_mock_plans_a_fade_a_beat_both_speeds_or_fails_a_broken_stream() -> None:
    fade, beat = asked("memory:mock:one"), asked("memory:mock:two:beat")
    both, broken = asked("memory:mock:two:both"), asked("memory:mock:broken")
    events: list[Event] = []
    for each in (fade, beat, both, broken):
        mock.prepare_transition(each, events.append)
    beat_plan = replace(FADE, beat=True, grid_out=GRID, grid_in=GRID)
    assert events == [
        TransitionPlanned(fade, FADE),
        TransitionPlanned(beat, beat_plan),
        TransitionPlanned(both, replace(beat_plan, speed_out=0.98)),
        TransitionFailed(broken, "mock stream broken"),
    ]


def test_the_mock_hands_over_at_once_only_for_a_handover_stream() -> None:
    first, second = ArmTransition("q2"), ArmTransition("q3")
    planned: list[Event] = []
    handed: list[Event] = []
    mock.prepare_transition(asked("memory:mock:one"), planned.append)
    mock.prepare_transition(asked("memory:mock:two:handover"), planned.append)
    mock.arm_transition(first, handed.append)
    mock.prepare_transition(asked("memory:mock:three"), planned.append)
    mock.arm_transition(second, handed.append)
    assert handed == [
        DeckHandedOver(first, 0, 0.0, 0.0),
        TransitionEnded(first, 0, 0.0, True),
    ]


def test_the_mock_keeps_each_drop() -> None:
    mock.drop_transition(drop := DropTransition(), list[Event]().append)
    assert mock.sent[-1:] == [drop]


def test_a_plan_its_grids_and_a_missed_transition_are_frozen() -> None:
    with pytest.raises(FrozenInstanceError):
        delattr(FADE, "beat")
    with pytest.raises(FrozenInstanceError):
        delattr(GRID, "bpm")
    with pytest.raises(FrozenInstanceError):
        delattr(TransitionMissed(ArmTransition("q1")), "of")


def test_a_plan_says_why_with_one_of_eight_codes() -> None:
    (codes, _) = get_args(get_type_hints(Plan)["reason"])
    assert " ".join(get_args(codes)) == (
        "no_end short_end short_start unsteady_end unsteady_start far_tempos no_phase"
        " failed"
    )
