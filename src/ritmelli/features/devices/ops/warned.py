from dataclasses import replace

from ritmelli.features.devices.ops.headphones_unopened import headphones_unopened
from ritmelli.features.devices.ops.is_listed import is_listed
from ritmelli.features.devices.ops.pending_setup import pending_setup
from ritmelli.features.devices.ops.wanted import DEFAULT
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, State, message


def warned(
    state: State,
    mic: str | None,
    headphones: str | None,
    /,
    *,
    earlier: bool = False,
    refused: bool = False,
) -> State:
    """An `earlier` open, with a newer one on its way, adds no device to the ones that
    the deck says are missing. It brings those up to date or takes them off, and takes
    `devices.unopened` off. With no microphone it changes nothing. The default
    headphones that `refused` are said until some open, and the setup of `mic` is said
    until it ends."""
    error, devices = state[PlaybackState].error, state[DevicesState]
    key = "" if error is None else error.key
    if mic is None:
        alone = message(__name__, "devices.missing_mic_none")
        return state if earlier else errored(state, alone)
    preparing = message(__name__, "devices.mic_setup_running", name=mic)
    if error == preparing and pending_setup(mic)[0] in devices.mic_setup_for:
        return state
    still_refused = key == "devices.unopened_headphones" and headphones_unopened(state)
    if refused or still_refused:
        return errored(state, message(__name__, "devices.unopened_headphones"))
    if earlier and key != "devices.missing_both":
        if key != "devices.missing_mic":
            devices = replace(devices, chosen_mic=DEFAULT)
        if not key.startswith("devices.missing_headphones"):
            devices = replace(devices, chosen_headphones=DEFAULT)
    said = _missing(devices, mic, headphones)
    ours = key.startswith(("devices.missing_", "devices.unopened"))
    return errored(state, said) if said is not None or ours else state


def _missing(
    devices: DevicesState, mic: str, headphones: str | None, /
) -> Message | None:
    chosen, named = devices.chosen_mic, devices.chosen_headphones
    mic_gone = chosen != DEFAULT and not is_listed(chosen, (mic,))
    if named in (DEFAULT, "") or is_listed(named, (headphones,)):
        if not mic_gone:
            return None
        return message(__name__, "devices.missing_mic", name=chosen, given=mic)
    if mic_gone:
        used = _used(mic, headphones)
        return message(
            __name__, "devices.missing_both", name=chosen, given=named, used=used
        )
    if headphones is None:
        return message(__name__, "devices.missing_headphones_none", name=named)
    return message(__name__, "devices.missing_headphones", name=named, given=headphones)


def _used(mic: str, headphones: str | None, /) -> Message:
    if headphones is None:
        return message(__name__, "devices.missing_both.used.none", name=mic)
    return message(
        __name__, "devices.missing_both.used.headphones", name=mic, given=headphones
    )
