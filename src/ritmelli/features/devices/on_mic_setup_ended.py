from dataclasses import replace

from ritmelli.features.devices.ops.left import left
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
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
        return Outcome(state.put(checked), effects=(wanted(state), every))
    if left(devices, event.of.mic):
        running = message(__name__, "devices.mic_setup_running", name=event.of.mic)
        error = state[PlaybackState].error
        return Outcome(errored(state.put(ended), None if error == running else error))
    not_ready = message(__name__, "devices.mic_not_ready", name=event.of.mic)
    return Outcome(errored(state.put(ended), not_ready))
