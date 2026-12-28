from dataclasses import replace

from ritmelli.features.devices.ops.is_listed import is_listed
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State, message
from ritmelli.ports.sound_device.effects import RunMicSetup

OPENING = "\0"


def opening(devices: DevicesState) -> DevicesState:
    """Each open without a lane gets one reply, in order, on the devices rail."""
    return replace(devices, mics_waiting=(OPENING, *devices.mics_waiting))


def answered(devices: DevicesState) -> DevicesState:
    return replace(devices, mics_waiting=devices.mics_waiting[1:])


def mic_ready(devices: DevicesState, mic: str) -> DevicesState:
    ready = mic.lower()
    waiting = tuple(name for name in devices.mics_waiting if name.lower() != ready)
    return replace(devices, silent_checked=True, mics_waiting=waiting)


def pending_setup(mic: str) -> str:
    return "\0" + mic.lower()


def answer_waiting(state: State, mic: str | None = None) -> Outcome[Result]:
    devices = state[DevicesState]
    setups, waiting = devices.mic_setup_for, devices.mics_waiting
    if mic is not None and pending_setup(mic) not in setups:
        waiting = (*waiting, mic)
        error = state[PlaybackState].error
        if error is not None and error.key == "devices.mic_setup_running":
            if error.params["name"] in setups:
                state = errored(state, None)
    if OPENING in waiting or (devices.list_read and not devices.inputs):
        return Outcome(state.put(replace(devices, mics_waiting=waiting)))
    effects: list[RunMicSetup] = []
    for name in waiting:
        if is_listed(name, setups):
            warning = message(__name__, "devices.mic_not_ready", name=name)
            state = errored(state, warning)
        elif pending_setup(name) not in setups:
            setups = (*setups, pending_setup(name))
            effects.append(RunMicSetup(name))
            running = message(__name__, "devices.mic_setup_running", name=name)
            state = errored(state, running)
    done = replace(devices, mic_setup_for=setups, mics_waiting=())
    return Outcome(state.put(done), effects=tuple(effects))
