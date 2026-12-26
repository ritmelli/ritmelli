from ritmelli.features.devices.ops.headphones_unopened import headphones_unopened
from ritmelli.features.devices.ops.wanted import DEFAULT
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, State, message


def warned(state: State, mic: str, headphones: str | None, /) -> State:
    error = state[PlaybackState].error
    key = "" if error is None else error.key
    if key == "devices.unopened_headphones" and headphones_unopened(state):
        return state
    said = _missing(state[DevicesState], mic, headphones)
    ours = key.startswith(("devices.missing_", "devices.unopened"))
    return errored(state, said) if said is not None or ours else state


def _missing(
    devices: DevicesState, mic: str, headphones: str | None, /
) -> Message | None:
    chosen, named = devices.chosen_mic, devices.chosen_headphones
    mic_gone = chosen not in (DEFAULT, mic)
    if named in (DEFAULT, "", headphones):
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
