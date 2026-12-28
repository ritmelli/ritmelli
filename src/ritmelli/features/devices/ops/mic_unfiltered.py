from dataclasses import replace

from ritmelli.features.devices.ops.prepare_mic import pending_setup, prepare_mic
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State


def mic_unfiltered(state: State, mic: str, /) -> Outcome[Result]:
    devices = state[DevicesState]
    if not devices.list_read or devices.inputs:
        return prepare_mic(state, mic)
    if pending_setup(mic) in devices.mic_setup_for:
        return Outcome(state)
    waits = replace(devices, mics_waiting=(*devices.mics_waiting, mic))
    error = state[PlaybackState].error
    if error is not None and error.key == "devices.mic_setup_running":
        ended = error.params["name"] in devices.mic_setup_for
        error = None if ended else error
    return Outcome(errored(state.put(waits), error))
