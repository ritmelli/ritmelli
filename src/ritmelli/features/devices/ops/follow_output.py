from dataclasses import replace

from ritmelli.features.devices.ops.default_mic import first_physical
from ritmelli.features.devices.ops.is_listed import is_listed
from ritmelli.features.devices.ops.no_mic import no_mic
from ritmelli.features.devices.ops.track_open import CHECKING, OPENING
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.ops.warned import warned
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State


def output_wanted(state: State, /) -> str | None:
    """The output of the list where the music should play, as the list writes it."""
    devices, name = state[DevicesState], wanted(state).headphones
    if name == DEFAULT:
        name = first_physical(devices.default_output)
    return next((each for each in devices.outputs if is_listed(name, (each,))), None)


def output_moved(before: State, after: State, /) -> bool:
    """With no microphone in the list. An open on its way for an output counts as done.
    With no output left, an open that is refused says what the PC lacks. An empty list
    can be Windows starting its sound again, so a microphone in use waits for more."""
    old, output = before[DevicesState], output_wanted(after)
    playing, waiting = old.active_headphones, old.mics_waiting
    opens = any(name.startswith(OPENING) and name != CHECKING for name in waiting)
    if opens and (asked := output_wanted(before)) is not None:
        playing = asked
    elif old.active_mic is None and playing is None and not old.list_read:
        return False
    if output is None:
        new = after[DevicesState]
        if playing in new.outputs:
            return False
        if playing is None:
            return wanted(before) != wanted(after)
        return old.active_mic is None or bool(new.inputs or new.outputs)
    return output != playing


def without_mic(state: State, /) -> State:
    """The music goes on once the only microphone left, and the deck says that none is
    there."""
    devices = state[DevicesState]
    plays = devices.active_headphones in devices.outputs
    if devices.active_mic is None or not plays or not no_mic(state):
        return state
    alone = state.put(replace(devices, active_mic=None))
    return warned(alone, None, devices.active_headphones)
