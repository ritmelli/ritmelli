from dataclasses import replace

from ritmelli.audio.effects import VoicePresetTaken
from ritmelli.features.voice.ops.pedal import switched
from ritmelli.features.voice.ops.used import counted
from ritmelli.features.voice.state import Pedal, VoiceState
from ritmelli.kernel import Outcome, Rejected, Result, State, on


@on(VoicePresetTaken)
def voice_preset_taken(state: State, event: VoicePresetTaken, /) -> Outcome[Result]:
    voice = state[VoiceState]
    if voice.asked is None:
        return Outcome(state)
    taken = event.error == 0 and event.by_app != "missing"
    if voice.asked == "none" or taken or event.by_app == "chain":
        kept, saved = counted(voice, voice.asked)
        marked = replace(kept, effect=voice.asked, asked=None)
        return Outcome(state.put(marked), effects=saved)
    raw = replace(voice, effect="none", asked=None)
    match switched(voice, "none"), voice.pedal:
        case (stop,), Pedal() as pedal:
            off = replace(raw, pedal=replace(pedal, step=None, progress=None))
            said = Rejected("voice.changer.filter")
            return Outcome(state.put(off), effects=(stop,), rejected=said)
        case _:
            pass
    refused = "voice.no_voice_dll" if event.by_app == "missing" else "voice.refused"
    return Outcome(state.put(raw), rejected=Rejected(refused))
