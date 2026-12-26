from dataclasses import replace

from ritmelli.features.devices.ops.default_mic import default_mic
from ritmelli.features.devices.ops.left import left
from ritmelli.features.devices.ops.mic_setup_over import mic_setup_over
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State, message, on
from ritmelli.ports.sound_device.effects import CheckDevices, MicChecked, RunMicSetup


@on(MicChecked)
def mic_checked(state: State, event: MicChecked, /) -> Outcome[Result]:
    devices, error = state[DevicesState], state[PlaybackState].error
    if event.filtered:
        warned = error is not None and error.key.startswith("devices.mic_")
        ready = errored(state, None) if warned else state
        if devices.silent_checked:
            return Outcome(ready)
        checked = replace(devices, silent_checked=True)
        check = CheckDevices(only_recorded=True)
        return Outcome(ready.put(checked), effects=(check,))
    no_other = wanted(state).mic == DEFAULT and default_mic(devices) is None
    if no_other and left(devices, event.mic):
        return Outcome(mic_setup_over(state))
    if event.mic in devices.mic_setup_for:
        not_ready = message(__name__, "devices.mic_not_ready", name=event.mic)
        return Outcome(errored(state, not_ready))
    running = message(__name__, "devices.mic_setup_running", name=event.mic)
    if error == running:
        return Outcome(state)
    return Outcome(errored(state, running), effects=(RunMicSetup(event.mic),))
