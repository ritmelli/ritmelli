from dataclasses import replace

from ritmelli.features.devices.ops.is_listed import is_listed
from ritmelli.features.devices.ops.mic_unfiltered import mic_unfiltered
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import CheckDevices, MicChecked


@on(MicChecked)
def mic_checked(state: State, event: MicChecked, /) -> Outcome[Result]:
    devices, error = state[DevicesState], state[PlaybackState].error
    if event.filtered:
        warned = error is not None and error.key.startswith("devices.mic_")
        ready = errored(state, None) if warned else state
        waiting = tuple(
            mic for mic in devices.mics_waiting if not is_listed(mic, (event.mic,))
        )
        checked = replace(devices, silent_checked=True, mics_waiting=waiting)
        effects = () if devices.silent_checked else (CheckDevices(only_recorded=True),)
        return Outcome(ready.put(checked), effects=effects)
    return mic_unfiltered(state, event.mic)
