from dataclasses import replace

from ritmelli.features.devices.ops.is_listed import is_listed
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.kernel import Outcome, Result, State, message
from ritmelli.ports.sound_device.effects import RunMicSetup


def pending_setup(mic: str, /) -> str:
    """Only finished setups use the plain name in mic_setup_for. A Windows
    device name cannot contain a null character."""
    return "\0" + mic.lower()


def prepare_mic(state: State, mic: str, /) -> Outcome[Result]:
    devices = state[DevicesState]
    pending = pending_setup(mic)
    if pending in devices.mic_setup_for:
        return Outcome(state)
    if is_listed(mic, devices.mic_setup_for):
        not_ready = message(__name__, "devices.mic_not_ready", name=mic)
        return Outcome(errored(state, not_ready))
    running = message(__name__, "devices.mic_setup_running", name=mic)
    asked = replace(devices, mic_setup_for=(*devices.mic_setup_for, pending))
    return Outcome(errored(state.put(asked), running), effects=(RunMicSetup(mic),))
