from dataclasses import replace

from ritmelli.audio.core.meters import Meter
from ritmelli.audio.mock import meter
from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import (
    READER_AGAIN_S,
    READER_LOST_S,
    READER_REOPENS,
)
from ritmelli.health.episode import Episode
from ritmelli.health.episode_test import look
from ritmelli.health.rule import Check, rules
from ritmelli.health.rules.unread_filter import absent_filter, unread_filter
from ritmelli.kernel import State

MIC = "Microfone Secreto (USB)"
CABLE = "CABLE Output (VB-Audio Virtual Cable)"
READ = meter(0, 0.0)
UNREAD = replace(READ, readers=0)
UNREAD_NOW = replace(UNREAD, headroom_min_ms=12.0)
NO_RING = replace(UNREAD, ring=False)
READY = DevicesState(active_mic=MIC, silent_checked=True)
SET_UP = replace(READY, mic_setup_for=(MIC,))
LOST = replace(READY, reader_lost=True, reader_reopens=int(READER_REOPENS))


def see(check: Check, *looks: tuple[float, State, Meter]) -> None:
    [found] = [each for each in rules if each.check is check]
    episode = Episode(found)
    for at, state, heard in looks:
        now = look(at, state)._replace(meter=heard)
        episode.see(now, now)


def watch(*looks: tuple[float, DevicesState, Meter]) -> None:
    states = [(at, State().put(devices), heard) for at, devices, heard in looks]
    for check in (unread_filter, absent_filter):
        see(check, *states)


def told(recorded: Told, /) -> list[tuple[str, dict[str, float]]]:
    assert "Secreto" not in str(recorded)
    return [(each["code"], each["numbers"]) for each in recorded]


def test_a_filter_that_stops_reading_is_told_after_the_last_reopen_until_it_reads(
    recorded: Told,
) -> None:
    last_reopen = READER_LOST_S + (READER_REOPENS - 1) * READER_AGAIN_S
    watch((0.0, LOST, UNREAD_NOW), (last_reopen, LOST, UNREAD_NOW))
    watch((0.0, LOST, UNREAD_NOW), (89.0, LOST, UNREAD_NOW))
    assert recorded == []
    stopped = [(at, LOST, UNREAD_NOW) for at in (0.0, 90.0, 94.0)]
    watch(*stopped, (95.0, READY, READ))
    assert told(recorded) == [
        ("devices.filter_unread", {"over": False, "reopens": 3, "read_before": True}),
        ("devices.filter_unread", {"over": True, "lasted_seconds": 95.0}),
    ]


def test_a_filter_that_never_read_is_told_and_another_mic_starts_the_wait_over(
    recorded: Told,
) -> None:
    other = replace(READY, active_mic="Nome Secreto")
    watch((0.0, READY, UNREAD), (60.0, other, UNREAD), (149.0, other, UNREAD))
    assert recorded == []
    watch((0.0, READY, UNREAD), (60.0, other, UNREAD), (150.0, other, UNREAD))
    never = {"over": False, "reopens": 0, "read_before": False}
    assert told(recorded) == [("devices.filter_unread", never)]


def test_a_filter_that_never_loads_is_told_and_a_ring_that_comes_late_is_not(
    recorded: Told,
) -> None:
    late = [(at, READY, NO_RING) for at in (0.0, 59.0)]
    watch(*late, (60.0, READY, READ), (150.0, READY, READ))
    assert recorded == []
    for devices in (READY, SET_UP):
        watch((0.0, devices, NO_RING), (90.0, devices, NO_RING))
    assert told(recorded) == [
        ("devices.filter_absent", {"over": False, "setup_asked": False}),
        ("devices.filter_absent", {"over": False, "setup_asked": True}),
    ]


def test_a_mic_that_may_have_no_filter_and_no_mic_are_not_told(
    recorded: Told,
) -> None:
    cable = DevicesState(active_mic=CABLE, mic_setup_for=(CABLE,))
    none = replace(READY, active_mic=None)
    for devices in (cable, none):
        for heard in (UNREAD, NO_RING):
            watch((0.0, devices, heard), (90.0, devices, heard))
    after_another = replace(cable, silent_checked=True)
    for heard in (UNREAD_NOW, replace(UNREAD_NOW, ring=False)):
        watch((0.0, after_another, heard), (90.0, after_another, heard))
    assert recorded == []


def test_a_mic_the_app_set_up_and_one_ready_after_another_are_told(
    recorded: Told,
) -> None:
    lost = replace(SET_UP, reader_lost=True)
    for devices, heard in ((SET_UP, UNREAD), (lost, UNREAD_NOW), (READY, UNREAD_NOW)):
        watch((0.0, devices, heard), (90.0, devices, heard))
    codes = [code for code, _ in told(recorded)]
    assert codes == ["devices.filter_unread"] * 3
    assert [each["numbers"]["read_before"] for each in recorded] == [0, 1, 0]
