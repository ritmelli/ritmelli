from dataclasses import replace

from ritmelli.features.devices.ops.last_mic_left import last_mic_left
from ritmelli.features.devices.ops.mic_setup_over import mic_setup_over
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.kernel import Outcome, Result, State, message, on
from ritmelli.ports.sound_device.effects import CheckDevices, MicSetupEnded


@on(MicSetupEnded)
def mic_setup_ended(state: State, event: MicSetupEnded, /) -> Outcome[Result]:
    devices = state[DevicesState]
    mics = tuple(dict.fromkeys((*devices.mic_setup_for, event.of.mic)))
    ended = replace(devices, mic_setup_for=mics)
    if event.error is None:
        checked = replace(ended, silent_checked=True)
        every = CheckDevices(only_recorded=False)
        if devices.choosing is not None:
            answer_opens_again = replace(checked, list_reopens=-1)
            return Outcome(state.put(answer_opens_again), effects=(every,))
        return Outcome(state.put(checked), effects=(wanted(state), every))
    if last_mic_left(state, event.of.mic):
        return Outcome(mic_setup_over(state.put(ended)))
    not_ready = message(__name__, "devices.mic_not_ready", name=event.of.mic)
    return Outcome(errored(state.put(ended), not_ready))
