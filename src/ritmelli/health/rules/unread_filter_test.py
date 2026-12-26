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
UNREAD = replace(READ, readers=0, headroom_min_ms=12.0)
NO_RING = replace(READ, readers=0, ring=False)
READY = DevicesState(active_mic=MIC, silent_checked=True)
SET_UP = replace(READY, mic_setup_for=(MIC,))
LOST = replace(READY, reader_lost=True, reader_reopens=3)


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
    watch((0.0, LOST, UNREAD), (last_reopen, LOST, UNREAD))
    watch((0.0, LOST, UNREAD), (89.0, LOST, UNREAD))
    assert recorded == []
    watch((0.0, LOST, UNREAD), (90.0, LOST, UNREAD), (95.0, READY, READ))
    assert told(recorded) == [
        ("devices.filter_unread", {"over": False, "reopens": 3, "read_before": True}),
        ("devices.filter_unread", {"over": True, "lasted_seconds": 95.0}),
    ]


def test_a_filter_that_never_read_is_told_and_another_mic_starts_the_wait_over(
    recorded: Told,
) -> None:
    other = replace(READY, active_mic="Nome Secreto")
    for heard in (UNREAD, NO_RING):
        watch((0.0, READY, heard), (60.0, other, heard), (149.0, other, heard))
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
    other_set_up = replace(READY, mic_setup_for=("Nome Secreto",))
    for devices in (other_set_up, SET_UP):
        watch((0.0, devices, NO_RING), (90.0, devices, NO_RING))
    assert told(recorded) == [
        ("devices.filter_absent", {"over": False, "setup_asked": False}),
        ("devices.filter_absent", {"over": False, "setup_asked": True}),
    ]


def test_a_mic_that_may_have_no_filter_and_no_mic_are_not_told(
    recorded: Told,
) -> None:
    setup_failed = replace(SET_UP, silent_checked=False)
    cable = replace(READY, active_mic=CABLE, mic_setup_for=(CABLE,))
    none = replace(READY, active_mic=None)
    for devices in (setup_failed, cable, none):
        for heard in (UNREAD, NO_RING):
            watch((0.0, devices, heard), (90.0, devices, heard))
    assert recorded == []


def test_a_set_up_mic_and_a_ready_cable_stay_told_when_the_devices_open_again(
    recorded: Told,
) -> None:
    for devices in (SET_UP, replace(SET_UP, active_mic=CABLE)):
        lost = replace(devices, reader_lost=True)
        watch((0.0, lost, UNREAD), (90.0, lost, UNREAD), (100.0, devices, UNREAD))
    stopped = {"over": False, "reopens": 0, "read_before": True}
    assert told(recorded) == [("devices.filter_unread", stopped)] * 2
