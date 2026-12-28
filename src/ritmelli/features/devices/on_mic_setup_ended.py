from dataclasses import replace

from ritmelli.features.devices.ops.mic_ready import mic_ready
from ritmelli.features.devices.ops.mic_unfiltered import mic_unfiltered
from ritmelli.features.devices.ops.prepare_mic import pending_setup
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import CheckDevices, MicSetupEnded


@on(MicSetupEnded)
def mic_setup_ended(state: State, event: MicSetupEnded, /) -> Outcome[Result]:
    devices = state[DevicesState]
    pending = pending_setup(event.of.mic)
    others = (name for name in devices.mic_setup_for if name != pending)
    mics = tuple(dict.fromkeys((*others, event.of.mic)))
    ended = replace(devices, mic_setup_for=mics)
    if event.error is None:
        checked = mic_ready(ended, event.of.mic)
        every = CheckDevices(only_recorded=False)
        if devices.choosing is not None:
            answer_opens_again = replace(checked, list_reopens=-1)
            return Outcome(state.put(answer_opens_again), effects=(every,))
        return Outcome(state.put(checked), effects=(wanted(state), every))
    return mic_unfiltered(state.put(ended), event.of.mic)
