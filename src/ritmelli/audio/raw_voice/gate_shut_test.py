from ritmelli.audio.raw_voice.gate import Blocked, Gate
from ritmelli.audio.raw_voice.gate_test import OPEN, Seen, hear, said


def test_a_mute_drops_the_held_voice_and_the_next_one_waits_for_the_discard() -> None:
    gate = Gate()
    assert len(hear(gate, -510, 170)) == 1
    assert hear(gate, 170, 250, Seen(permission=0)) == []
    assert gate.blocked == "closed"
    heard = hear(gate, 250, 960, Seen(permission=8))
    assert gate.blocked is None
    ms, first = heard[0]
    assert (ms, first.generation, first.start) == (910, 2, 0)
    assert first.pcm.tolist() == said(760).tolist()


def test_each_reason_shuts_the_gate_by_itself_and_each_return_is_a_generation() -> None:
    gate = Gate()
    reasons: list[tuple[Blocked, Seen | None, Blocked | None]] = [
        ("no_filter", None, None),
        ("closed", Seen(permission=0), None),
        ("app_stopped", Seen(app_ms=61), None),
        ("unknown_mic", Seen(stranger=True), None),
        ("no_filter", Seen(voice_ms=101), None),
        ("late", Seen(whole=False), None),
        ("windows_mute", OPEN, "windows_mute"),
        ("call_mute", OPEN, "call_mute"),
    ]
    gate.take(-0.01, OPEN, None)
    for turn, (reason, look, shut) in enumerate(reasons):
        gate.take(turn / 50, OPEN, None)
        assert gate.blocked is None
        gate.take(turn / 50 + 0.01, look, shut)
        assert gate.blocked == reason
    heard = hear(gate, 160, 900)
    assert {block.generation for _, block in heard} == {len(reasons) + 1}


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
    hear(gate, -510, 10)
    assert gate.take(0.04, Seen(pcm=said(40)), None) == ()
    assert gate.blocked is None
    assert hear(gate, 50, 190) == []
    assert gate.take(0.221, OPEN, None) == ()
    assert gate.blocked == "late"
    gate.take(0.23, OPEN, None)
    assert gate.blocked is None
