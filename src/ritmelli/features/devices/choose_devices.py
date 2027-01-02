"""Choose the microphone, the headphones or both. The sound opens again, and both are
saved. Only a device the call names must be connected. When it does not open, the call
refuses and the devices from before come back. The default microphone of a PC with none
is the exception. A microphone chosen while the default headphones are unopened opens
alone, and they are tried again after it.
See the POST /api/devices in `server.py:2323-2336` of `v0.7.0` and
`engine.py:1628-1649` of `v0.7.0`.
"""

from dataclasses import dataclass, replace

from ritmelli.features.devices.ops.headphones_unopened import headphones_unopened
from ritmelli.features.devices.ops.no_mic import no_mic
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.ports.sound_device.effects import OpenDevices


@command(roles={Role.PC, Role.PHONE}, example={"mic": "default"})
@dataclass(frozen=True)
class ChooseDevices(Command):
    """mic is the name of a microphone, or default for the one Windows uses.
    headphones is the name of an output, default for the one Windows uses, or empty for
    none. A device left out stays as it is."""

    mic: str | None = None
    headphones: str | None = None

    def apply(self, state: State, /) -> Outcome[Result]:
        if self.mic == "":
            return Outcome(state, rejected=Rejected("devices.no_mic"))
        if self.mic is None and self.headphones is None:
            return Outcome(state)
        kept = wanted(state)
        mic = kept.mic if self.mic is None else self.mic
        headphones = kept.headphones if self.headphones is None else self.headphones
        devices = state[DevicesState]
        mic_to_open = not no_mic(state.put(replace(devices, chosen_mic=mic)))
        if self.headphones is None and headphones_unopened(state) and mic_to_open:
            headphones = None
        lane = "devices.choose_mic" if self.headphones is None else "devices.choose"
        if self.mic is None:
            lane = "devices.choose_headphones"
        asked = OpenDevices(mic, headphones or None, lane=lane)
        counted = replace(devices, reader_lost=False, reader_reopens=0, list_reopens=1)
        return Outcome(state.put(replace(counted, choosing=lane)), reply_on=asked)
