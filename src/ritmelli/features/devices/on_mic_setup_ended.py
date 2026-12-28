from dataclasses import replace

from ritmelli.features.devices.ops import answer_waiting as setup
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import CheckDevices, MicSetupEnded


@on(MicSetupEnded)
def mic_setup_ended(state: State, event: MicSetupEnded, /) -> Outcome[Result]:
    devices = state[DevicesState]
    pending = setup.pending_setup(event.of.mic)
    running = (pending, pending + "\0")
    others = (name for name in devices.mic_setup_for if name not in running)
    mics = tuple(dict.fromkeys((*others, event.of.mic)))
    ended = replace(devices, mic_setup_for=mics)
    if event.error is None:
        checked = setup.mic_ready(ended, event.of.mic)
        every = CheckDevices(only_recorded=False)
        if devices.choosing is not None:
            answer_opens_again = replace(checked, list_reopens=-1)
            return Outcome(state.put(answer_opens_again), effects=(every,))
        return Outcome(state.put(setup.opening(checked)), (wanted(state), every))
    if pending + "\0" in devices.mic_setup_for:
        return Outcome(state.put(ended))
    return setup.answer_waiting(state.put(ended), event.of.mic)
