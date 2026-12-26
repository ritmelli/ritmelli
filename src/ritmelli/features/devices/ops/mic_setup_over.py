from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import State, message


def mic_setup_over(state: State, mic: str, /) -> State:
    """The deck of a microphone that left: the text of its setup goes once the setup
    is over, and any other error stays."""
    running = message(__name__, "devices.mic_setup_running", name=mic)
    over = mic in state[DevicesState].mic_setup_for
    said = state[PlaybackState].error == running
    return errored(state, None) if over and said else state
