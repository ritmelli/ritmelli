from ritmelli.features.voice.state import VoiceState
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.kernel import Constant

UNTAKEN_S = Constant(
    3.0, "s", why="A filter that reads the ring answers an effect in its next block."
)


@rule("voice.effect_not_taken", after=UNTAKEN_S)
def untaken_effect(now: Look, _before: Look, /) -> Wrong | None:
    voice, readers = now.state[VoiceState], now.meter.readers
    preparing = voice.pedal is not None and voice.pedal.step is not None
    if voice.asked is None or preparing or not readers:
        return None
    fields = {"readers": readers, "turning_off": voice.asked == "none"}
    return Wrong(voice.asked, fields)
