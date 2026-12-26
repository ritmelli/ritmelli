from dataclasses import replace

from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.kernel import Outcome, Result, State, message, on
from ritmelli.ports.clock.effects import Wait
from ritmelli.ports.sound_device.effects import CheckDevices, MicSetupEnded
from ritmelli.ports.sound_device.tuning import WATCH_S


@on(MicSetupEnded)
def mic_setup_ended(state: State, event: MicSetupEnded, /) -> Outcome[Result]:
    devices = state[DevicesState]
    mics = tuple(dict.fromkeys((*devices.mic_setup_for, event.of.mic)))
    ended = replace(devices, mic_setup_for=mics)
    if event.error is None:
        checked = replace(ended, silent_checked=True)
        every = CheckDevices(only_recorded=False)
        if devices.choosing is not None:
            later = Wait(WATCH_S, lane="devices.mic_setup")
            return Outcome(state.put(checked), effects=(later, every))
        return Outcome(state.put(checked), effects=(wanted(state), every))
    not_ready = message(__name__, "devices.mic_not_ready", name=event.of.mic)
    return Outcome(errored(state.put(ended), not_ready))
