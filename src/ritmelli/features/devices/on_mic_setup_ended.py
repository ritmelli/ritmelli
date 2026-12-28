from dataclasses import replace

from ritmelli.features.devices.ops.answer_waiting import answer_waiting
from ritmelli.features.devices.ops.mic_ready import mic_ready
from ritmelli.features.devices.ops.pending_setup import pending_setup
from ritmelli.features.devices.ops.track_open import track_open
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import CheckDevices, MicSetupEnded


@on(MicSetupEnded)
def mic_setup_ended(state: State, event: MicSetupEnded, /) -> Outcome[Result]:
    devices = state[DevicesState]
    running = pending_setup(event.of.mic)
    others = (name for name in devices.mic_setup_for if name not in running)
    mics = tuple(dict.fromkeys((*others, event.of.mic)))
    ended = replace(devices, mic_setup_for=mics)
    if event.error is None:
        waiting = mic_ready(ended.mics_waiting, event.of.mic)
        checked = replace(ended, silent_checked=True, mics_waiting=waiting)
        every = CheckDevices(only_recorded=False)
        if devices.choosing is not None:
            answer_opens_again = replace(checked, list_reopens=-1)
            return Outcome(state.put(answer_opens_again), effects=(every,))
        return Outcome(state.put(track_open(checked)), (wanted(state), every))
    if running[1] in devices.mic_setup_for:
        return Outcome(state.put(ended))
    return answer_waiting(state.put(ended), event.of.mic)
