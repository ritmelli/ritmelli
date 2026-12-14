"""Choose the voice effect. Its preset goes to the filter at the rate of the microphone,
and the effect is marked once the filter takes it. When the filter refuses it, or it
does not fit that rate and goes empty, the app runs it through voz.dll for the game and
marks it, or refuses and the voice goes to the game with no effect. With no ring, the
app runs it through voz.dll for the headphones and marks it at once, or refuses with no
voz.dll. An unknown id refuses. Not saved: the app starts with no effect.
An effect marked in place of another counts one more use in used, which is saved; none
and the voice changer pedal count nothing.
The voice changer pedal sends the empty preset and starts the voice changer, and with no
speaker pitch the pedal asks to say something. Leaving the pedal stops it.
See the effect of POST /api/settings in `server.py:2229-2235` of `v0.7.0` and
`engine.py:1696-1712` of `v0.7.0`.
"""

from dataclasses import dataclass, replace

from ritmelli.audio.effects import SendVoicePreset
from ritmelli.features.voice.ops.pedal import started, switched
from ritmelli.features.voice.ops.preset_of import preset_of
from ritmelli.features.voice.state import Pedal, VoiceState
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.ports.voice_changer.effects import StartVoiceChanger, StopVoiceChanger


@command(roles={Role.PC, Role.PHONE}, example={"id": "none"})
@dataclass(frozen=True)
class VoiceEffect(Command):
    """id is the id of an effect in the effects of the voice slice,
    and none is no effect."""

    id: str

    def apply(self, state: State, /) -> Outcome[Result]:
        voice = state[VoiceState]
        if self.id not in ("none", *(each.id for each in voice.effects)):
            return Outcome(state, rejected=Rejected("voice.no_effect", name=self.id))
        data = preset_of(self.id, voice.rate)
        sent = SendVoicePreset(data, preset_of(self.id, 48000), lane="voice.preset")
        changed = switched(voice, self.id)
        match changed, voice.pedal:
            case (StartVoiceChanger(speaker_hz=hz),), Pedal() as pedal:
                voice = replace(voice, pedal=started(pedal, hz))
            case (StopVoiceChanger(),), Pedal() as pedal:
                voice = replace(voice, pedal=replace(pedal, step=None, progress=None))
            case _:
                pass
        asked = replace(voice, asked=self.id)
        return Outcome(state.put(asked), effects=changed, reply_on=sent)
