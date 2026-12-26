from dataclasses import replace

from ritmelli.audio.core.meters import Meter
from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.voice.state import Pedal, VoiceState
from ritmelli.health.rules.unread_filter_test import NO_RING, READ, UNREAD, see
from ritmelli.health.rules.untaken_effect import untaken_effect
from ritmelli.kernel import State

ECHO = VoiceState(asked="eco")
OFF = VoiceState(asked="none", effect="eco")


def watch(*looks: tuple[float, VoiceState, Meter]) -> None:
    states = [(at, State().put(voice), heard) for at, voice, heard in looks]
    see(untaken_effect, *states)


def test_an_effect_the_filter_does_not_take_is_told_until_it_does(
    recorded: Told,
) -> None:
    watch((0.0, ECHO, READ), (2.9, ECHO, READ))
    assert recorded == []
    taken = [(at, VoiceState(effect="eco"), READ) for at in (5.0, 120.0)]
    watch((0.0, ECHO, READ), (3.0, ECHO, READ), *taken)
    two = replace(READ, readers=2)
    watch((0.0, OFF, two), (3.0, OFF, two))
    assert [(each["code"], each["numbers"]) for each in recorded] == [
        ("voice.effect_not_taken", {"over": False, "readers": 1, "turning_off": False}),
        ("voice.effect_not_taken", {"over": True, "lasted_seconds": 5.0}),
        ("voice.effect_not_taken", {"over": False, "readers": 2, "turning_off": True}),
    ]


def test_an_effect_waits_with_no_reader_and_while_the_voice_changer_prepares(
    recorded: Told,
) -> None:
    for heard in (UNREAD, NO_RING):
        watch((0.0, ECHO, heard), (60.0, ECHO, heard))
    pedal = Pedal(("deep",))
    for step in ("say", "listening", "ready"):
        preparing = replace(ECHO, pedal=replace(pedal, step=step))
        watch((0.0, preparing, READ), (60.0, preparing, READ))
    assert recorded == []
    ready = replace(ECHO, pedal=pedal)
    watch((0.0, ready, READ), (3.0, ready, READ))
    assert [each["code"] for each in recorded] == ["voice.effect_not_taken"]


def test_another_effect_asked_starts_the_wait_over(recorded: Told) -> None:
    other = VoiceState(asked="alien")
    watch((0.0, ECHO, READ), (2.0, other, READ), (4.9, other, READ))
    assert recorded == []
    watch((0.0, ECHO, READ), (2.0, other, READ), (5.0, other, READ))
    assert len(recorded) == 1
