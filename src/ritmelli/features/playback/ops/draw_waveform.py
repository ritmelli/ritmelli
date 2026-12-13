from ritmelli.audio.effects import DrawWaveform
from ritmelli.features.playback.on_waveform_drawn import Columns
from ritmelli.kernel import Outcome, State


def draw_waveform(
    state: State, stream: str, lane: str, /, *, kept: bool = False
) -> Outcome[Columns]:
    return Outcome(state, reply_on=DrawWaveform(stream, kept=kept, lane=lane))
