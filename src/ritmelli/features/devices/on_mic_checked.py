from ritmelli.features.devices.ops.answer_waiting import answer_waiting
from ritmelli.features.devices.ops.mic_ready import mic_ready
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
        checked = mic_ready(devices, event.mic)
        effects = () if devices.silent_checked else (CheckDevices(only_recorded=True),)
        return answer_waiting(Outcome(ready.put(checked), effects=effects))
    return answer_waiting(mic_unfiltered(state, event.mic))
