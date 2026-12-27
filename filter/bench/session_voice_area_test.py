import ctypes
import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import filter_test
import pytest
import session_voice_slots_test as slot_scenarios
import session_voice_test as scenarios
from bench import Bench, clock
from filter_test import MICROPHONE, ONE, Open
from filter_test import layout as layout
from filter_test import name as name
from filter_test import now as now
from filter_test import pytestmark as pytestmark
from raw_voice_open_test import ANYONE, map_of_the_system
from raw_voice_open_test import access as access
from raw_voice_open_test import any_maker as any_maker
from raw_voice_test import FILE, LAYOUT
from session_voice_test import Program, Session
from session_voice_test import session as session

from ritmelli.audio.ring import Layout, Ring, target_of
from ritmelli.audio.ring_test import text as text
from ritmelli.machine.protected_folder import DACL_SECURITY_INFORMATION
from ritmelli.ports.shared_memory.run import tick_ms

on_a_test_ring = filter_test.opened


def allow(area: ctypes.c_void_p, access: str) -> None:
    """Change who may open the area from now on. Who has it open keeps it."""
    advapi, rule = ctypes.WinDLL("advapi32"), ctypes.c_void_p()
    read = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    assert read(access, 1, ctypes.byref(rule), None)
    assert advapi.SetKernelObjectSecurity(area, DACL_SECURITY_INFORMATION, rule)
    ctypes.WinDLL("kernel32").LocalFree(rule)


@pytest.fixture
def opened(
    any_maker: None,
    access: str,
    on_a_test_ring: Open,
    name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Open]:
    """Opens the programs on a raw voice area that the system made. RawMic refuses one
    that this account may write in, so it may only while a program opens.

    A program on a microphone with no id opens before them and stays open. It has the
    voice of the ring and shuts it: what comes out came from the area. All it says is
    worth almost 0, a voice that may never leave."""
    used = LAYOUT | {"map": f"{name}Area"}
    (tmp_path / FILE.name).write_text(json.dumps(used), "utf-8")
    area = map_of_the_system(used["map"], access, used["RawVoiceArea"]["size"])

    def on_the_area(*microphones: str | None) -> tuple[Ring, *tuple[Bench, ...]]:
        allow(area, access + ANYONE)
        made = on_a_test_ring(*microphones)
        allow(area, access)
        return made

    monkeypatch.setattr(Session, "permits_again", True)
    ring, unaware = on_the_area(None)
    ring.target(target_of(MICROPHONE))
    unaware.block(ONE)
    speaking = Program(unaware, -1e-9, time.perf_counter(), 0.0)
    yield on_the_area
    speaking.close()
    ctypes.WinDLL("kernel32").CloseHandle(area)


@pytest.mark.timeout(60)
def test_nothing_said_in_a_mute_leaves_and_with_no_hold_and_no_discard_it_does(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    said_in_a_mute = scenarios.test_nothing_said_in_a_mute_leaves_and_with_no_hold_and_no_discard_it_does
    said_in_a_mute(session, 0.09, monkeypatch)


@pytest.mark.timeout(60)
@pytest.mark.parametrize(
    "scenario",
    [
        scenarios.test_a_mute_or_a_stop_undone_before_the_next_lap_lets_nothing_of_it_out,
        scenarios.test_after_a_switch_only_the_voice_of_the_new_microphone_leaves,
        scenarios.test_a_mute_given_while_the_sound_thread_stands_still_lets_nothing_out,
        slot_scenarios.test_a_mute_counts_while_another_program_on_the_microphone_stands_still,
    ],
)
def test_what_holds_through_the_ring_holds_through_the_area(
    session: Session, scenario: Callable[[Session], None]
) -> None:
    scenario(session)


@pytest.mark.timeout(60)
def test_a_microphone_with_no_id_and_every_slot_taken_do_not_shut_the_voice(
    session: Session, opened: Open, layout: Layout, now: list[int]
) -> None:
    slots = layout.constants["MICFX_LEITORES"]
    [ring] = opened()
    unaware, *_ = ring.raw_voice().source
    now[0] = tick_ms()
    clock(now[0])
    for _ in range(1, slots):
        session.open(None)
    session.open(MICROPHONE)
    session.share()
    session.hear(0.05)
    assert len(ring.readers()) == slots
    assert ring.raw_voice().source[0] == unaware != 0
    clock(-1)
    session.proves()
