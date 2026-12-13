from dataclasses import replace
from operator import itemgetter

from ritmelli.features.voice.ops.pedal import PEDAL
from ritmelli.features.voice.state import VoiceState
from ritmelli.storage.effects import SaveSettings


def _counts(used: str, /) -> dict[str, int]:
    counts: dict[str, int] = {}
    for each in used.split(","):
        effect_id, _, times = each.rpartition(":")
        if not (effect_id and times.isdecimal()):
            return {}
        counts[effect_id] = int(times)
    return counts


def counted(
    voice: VoiceState, chosen: str, /
) -> tuple[VoiceState, tuple[SaveSettings, ...]]:
    """chosen, the effect about to be marked, counts one more use in used, which is
    saved: <id>:<times> joined by commas, the most used first, and a tie in the order
    it had. none, the voice changer pedal and the effect already marked count nothing.
    A used that does not read that way starts again empty."""
    if chosen in ("none", PEDAL, voice.effect):
        return voice, ()
    counts = _counts(voice.used)
    counts[chosen] = counts.get(chosen, 0) + 1
    by_use = sorted(counts.items(), key=itemgetter(1), reverse=True)
    used = ",".join(f"{effect_id}:{times}" for effect_id, times in by_use)
    return replace(voice, used=used), (SaveSettings("voice.used", used),)
