from dataclasses import replace

from ritmelli.features.devices.ops.is_listed import is_listed
from ritmelli.features.devices.ops.pending_setup import pending_setup
from ritmelli.features.devices.ops.track_open import CHECKING, OPENING
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State, message
from ritmelli.ports.sound_device.effects import RunMicSetup


def answer_waiting(
    state: State, mic: str | None = None, *, finished: bool = False
) -> Outcome[Result]:
    devices = state[DevicesState]
    setups, waiting = devices.mic_setup_for, devices.mics_waiting
    if finished:
        waiting = tuple(name for name in waiting if name != CHECKING)
    if mic is not None and pending_setup(mic)[0] not in setups:
        waiting = (*waiting, mic)
        error = state[PlaybackState].error
        if error is not None and error.key == "devices.mic_setup_running":
            if error.params["name"] in setups:
                state = errored(state, None)
    pending_open = any(name.startswith(OPENING) for name in waiting)
    if pending_open or (devices.list_read and not devices.inputs):
        return Outcome(state.put(replace(devices, mics_waiting=waiting)))
    effects: list[RunMicSetup] = []
    error, mic_open = state[PlaybackState].error, devices.active_mic
    about_a_mic = error is not None and error.key.startswith("devices.mic_")
    mic_open_said = about_a_mic and error.params["name"] == mic_open
    for name in waiting:
        if is_listed(name, setups):
            if mic_open_said and not is_listed(name, (mic_open,)):
                continue
            warning = message(__name__, "devices.mic_not_ready", name=name)
            state = errored(state, warning)
        elif (pending := pending_setup(name)[0]) not in setups:
            setups = (*setups, pending)
            effects.append(RunMicSetup(name))
            running = message(__name__, "devices.mic_setup_running", name=name)
            state = errored(state, running)
    done = replace(devices, mic_setup_for=setups, mics_waiting=())
    return Outcome(state.put(done), effects=tuple(effects))
