from ritmelli.audio.raw_voice.gate import Blocked, Gate
from ritmelli.audio.raw_voice.gate_test import (
    DISCARD,
    FIRST,
    HOLD,
    LOOK_S,
    OPEN,
    Seen,
    hear,
)


def test_a_mute_drops_the_held_voice_and_the_next_one_waits_for_the_discard() -> None:
    gate = Gate()
    assert len(hear(gate, -1, FIRST + 1)) == 1
    back = FIRST + 9
    assert hear(gate, FIRST + 1, back, Seen(permission=0)) == []
    [(look, first)] = hear(gate, back, back + FIRST + 1)
    waited = 0.5 / LOOK_S + 1 + HOLD
    assert (look - back, first.generation, first.start) == (waited, 2, 0)


def test_each_reason_shuts_the_gate_by_itself_and_each_return_is_a_generation() -> None:
    gate = Gate()
    reasons: list[tuple[Blocked, Seen | None, Blocked | None]] = [
        ("no_filter", None, None),
        ("closed", Seen(permission=0), None),
        ("app_stopped", Seen(app_ms=900), None),
        ("unknown_mic", Seen(stranger=True), None),
        ("no_filter", Seen(voice_ms=900), None),
        ("late", Seen(whole=False), None),
        ("windows_mute", OPEN, "windows_mute"),
        ("call_mute", OPEN, "call_mute"),
    ]
    gate.take(-LOOK_S, OPEN, None)
    for turn, (reason, look, shut) in enumerate(reasons):
        gate.take(2 * turn * LOOK_S, OPEN, None)
        assert gate.blocked is None
        gate.take((2 * turn + 1) * LOOK_S, look, shut)
        assert gate.blocked == reason
    turns = len(reasons)
    [(_, block)] = hear(gate, 2 * turns, 2 * turns + FIRST + 1)
    assert block.generation == turns + 1


def test_the_first_reason_that_holds_is_the_one_told() -> None:
    gate = Gate()
    told = [gate.blocked]
    worst = Seen(permission=0, app_ms=61, voice_ms=101, stranger=True, whole=False)
    gate.take(0.0, None, "call_mute")
    told.append(gate.blocked)
    gate.take(0.01, worst, "call_mute")
    told.append(gate.blocked)
    for better in (
        {},
        {"permission": 7},
        {"app_ms": 60},
        {"stranger": False},
        {"voice_ms": 100},
        {"whole": True},
    ):
        worst = worst._replace(**better)
        gate.take(0.02, worst, None)
        told.append(gate.blocked)
    assert told == [
        "no_filter",
        "no_filter",
        "call_mute",
        "closed",
        "app_stopped",
        "unknown_mic",
        "no_filter",
        "late",
        None,
    ]


def test_a_late_look_drops_even_the_voice_that_was_due() -> None:
    gate = Gate()
    hear(gate, -DISCARD - 2, 1)
    gate.take(0.04, OPEN, None)
    assert gate.blocked is None
    assert hear(gate, 6, HOLD) == []
    late = (HOLD - 1) * LOOK_S + 0.041
    assert gate.take(late, OPEN, None) == ()
    assert gate.blocked == "late"
    assert gate.take(late + LOOK_S, OPEN, None) == ()
