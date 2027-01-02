from dataclasses import replace

from ritmelli.features.devices.ops.headphones_unopened import headphones_due
from ritmelli.features.devices.ops.is_listed import is_listed
from ritmelli.features.devices.ops.no_mic import no_mic
from ritmelli.features.devices.ops.pending_setup import PENDING
from ritmelli.features.devices.ops.track_open import CHECKING, OPENING
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import READER_AGAIN_S, READER_REOPENS
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait, Waited


@on(Waited)
def waited(state: State, event: Waited, /) -> Outcome[Result]:
    devices = state[DevicesState]
    if devices.choosing is not None:
        return Outcome(state)
    if event.of.lane == "devices.reader":
        return _lost_reader_waited(state)
    alone = devices.active_headphones is not None and no_mic(state)
    mic_enough = devices.active_mic is not None and not headphones_due(state)
    if mic_enough or alone:
        return Outcome(state)
    setup_runs = any(name.startswith(PENDING) for name in devices.mic_setup_for)
    if devices.active_mic is not None and setup_runs:
        return Outcome(state, effects=(event.of,))
    tried = replace(devices, list_reopens=devices.list_reopens + 1)
    again = replace(wanted(state), lane="devices.retry")
    marker = f"{OPENING}{again.lane}"
    pending = tuple(marker if n == CHECKING else n for n in devices.mics_waiting)
    return Outcome(state.put(replace(tried, mics_waiting=pending)), effects=(again,))


def _lost_reader_waited(state: State, /) -> Outcome[Result]:
    devices = state[DevicesState]
    count_stands = devices.reader_lost
    if not count_stands:
        return Outcome(state)
    counted = replace(devices, reader_reopens=devices.reader_reopens + 1)
    asked = replace(wanted(state), lane="devices.reader_reopen")
    headphones_play_with_no_mic = no_mic(state) and is_listed(
        devices.active_headphones, devices.outputs
    )
    reopen = () if headphones_play_with_no_mic else (asked,)
    if reopen:
        pending = (*devices.mics_waiting, f"{OPENING}{asked.lane}")
        counted = replace(counted, mics_waiting=pending)
    if counted.reader_reopens >= READER_REOPENS:
        return Outcome(state.put(counted), effects=reopen)
    again = Wait(READER_AGAIN_S, lane="devices.reader")
    return Outcome(state.put(counted), effects=(*reopen, again))
