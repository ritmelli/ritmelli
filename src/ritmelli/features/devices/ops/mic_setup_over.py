from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import State


def mic_setup_over(state: State, /) -> State:
    """The deck when a microphone left: the text of a setup that is over goes, of this
    microphone or of another. A setup on its way and any other error stay."""
    error, over = state[PlaybackState].error, state[DevicesState].mic_setup_for
    if error is None or error.key != "devices.mic_setup_running":
        return state
    return errored(state, None) if error.params["name"] in over else state
