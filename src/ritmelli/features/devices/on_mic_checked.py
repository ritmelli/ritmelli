from dataclasses import replace

from ritmelli.features.devices.ops.answer_waiting import answer_waiting
from ritmelli.features.devices.ops.mic_ready import mic_ready
from ritmelli.features.devices.ops.pending_setup import pending_setup
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import CheckDevices, MicChecked


@on(MicChecked)
def mic_checked(state: State, event: MicChecked, /) -> Outcome[Result]:
    devices, error = state[DevicesState], state[PlaybackState].error
    if (devices.choosing or devices.list_reopens) and devices.active_mic != event.mic:
        return Outcome(state)
    running = pending_setup(event.mic)
    current = running[event.filtered]
    setups = tuple(current if n in running else n for n in devices.mic_setup_for)
    devices = replace(devices, mic_setup_for=setups)
    if event.filtered:
        warned = error is not None and error.key.startswith("devices.mic_")
        ready = errored(state, None) if warned else state
        waiting = mic_ready(devices.mics_waiting, event.mic)
        checked = replace(devices, silent_checked=True, mics_waiting=waiting)
        done = answer_waiting(ready.put(checked), finished=True)
        if devices.silent_checked:
            return done
        check = CheckDevices(only_recorded=True)
        return replace(done, effects=(check, *done.effects))
    return answer_waiting(state.put(devices), event.mic, finished=True)
