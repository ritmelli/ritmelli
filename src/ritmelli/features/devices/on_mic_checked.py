from dataclasses import replace

from ritmelli.features.devices.ops import answer_waiting as setup
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import CheckDevices, MicChecked


@on(MicChecked)
def mic_checked(state: State, event: MicChecked, /) -> Outcome[Result]:
    devices, error = state[DevicesState], state[PlaybackState].error
    if devices.choosing and devices.active_mic != event.mic:
        return Outcome(state)
    pending = setup.pending_setup(event.mic)
    current = pending + "\0" if event.filtered else pending
    running = (pending, pending + "\0")
    setups = tuple(current if n in running else n for n in devices.mic_setup_for)
    devices = replace(devices, mic_setup_for=setups)
    if event.filtered:
        warned = error is not None and error.key.startswith("devices.mic_")
        ready = errored(state, None) if warned else state
        checked = setup.mic_ready(devices, event.mic)
        effects = () if devices.silent_checked else (CheckDevices(only_recorded=True),)
        done = setup.answer_waiting(ready.put(checked))
        return Outcome(done.state, effects=effects + done.effects)
    return setup.answer_waiting(state.put(devices), event.mic)
