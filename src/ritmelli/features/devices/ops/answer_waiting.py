from dataclasses import replace

from ritmelli.features.devices.ops.prepare_mic import prepare_mic
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Result


def answer_waiting(done: Outcome[Result], /) -> Outcome[Result]:
    """On return, let the open and its retries check the filter first. With no
    open, the list itself answers the waiting microphones."""
    devices = done.state[DevicesState]
    if not devices.inputs:
        return done
    after, effects = done.state.put(replace(devices, mics_waiting=())), done.effects
    for mic in devices.mics_waiting:
        answered = prepare_mic(after, mic)
        after, effects = answered.state, effects + answered.effects
    return Outcome(after, effects=effects)
