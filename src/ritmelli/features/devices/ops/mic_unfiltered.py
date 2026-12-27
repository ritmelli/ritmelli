from dataclasses import replace

from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State, message
from ritmelli.ports.sound_device.effects import RunMicSetup


def mic_unfiltered(state: State, mic: str, /) -> Outcome[Result]:
    """A microphone with no filter is prepared, unless the deck shows that its setup
    runs. Once a setup of it has ended, it is said not to be ready. While the last list
    has no input it waits, for the first list with one. Then the text of a setup goes
    when one of the microphone it names has ended, also when another of that same one
    still runs. Any other text stays."""
    devices, error = state[DevicesState], state[PlaybackState].error
    running = message(__name__, "devices.mic_setup_running", name=mic)
    if error == running and mic not in devices.mic_setup_for:
        return Outcome(state)
    if devices.list_read and not devices.inputs:
        waits = replace(devices, mics_waiting=(*devices.mics_waiting, mic))
        if error is not None and error.key == running.key:
            ended = error.params["name"] in devices.mic_setup_for
            error = None if ended else error
        return Outcome(errored(state.put(waits), error))
    if mic in devices.mic_setup_for:
        not_ready = message(__name__, "devices.mic_not_ready", name=mic)
        return Outcome(errored(state, not_ready))
    return Outcome(errored(state, running), effects=(RunMicSetup(mic),))
