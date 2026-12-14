import math

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.voice_changer.tuning import (
    HZ_MAX,
    HZ_MIN,
    PERCENTILE,
    PITCH_MEASURE_S,
    SHIFT_MAX,
)

PITCH_FRAMES_PER_S = 100


def semitone_shift(voice_hz: float, speaker_hz: float) -> float:
    return max(-SHIFT_MAX, min(SHIFT_MAX, 12 * math.log2(voice_hz / speaker_hz)))


def hz_or_none(value: object) -> float | None:
    if not isinstance(value, str | int | float):
        return None
    try:
        hz = float(value)
    except ValueError:
        return None
    return hz if HZ_MIN <= hz <= HZ_MAX else None


class PitchMeasure:
    def __init__(self, voice_hz: float) -> None:
        self._voice_hz = voice_hz
        self._pitched = np.zeros(0, np.float32)

    def add(self, f0: NDArray[np.float32]) -> float:
        self._pitched = np.concatenate([self._pitched, f0[f0 != 0]])
        return min(1.0, self._pitched.size / (PITCH_MEASURE_S * PITCH_FRAMES_PER_S))

    def done(self) -> tuple[float, float] | None:
        percentile = np.percentile(self._pitched, float(PERCENTILE))
        speaker_hz = hz_or_none(float(percentile))
        if speaker_hz is None:
            self._pitched = self._pitched[:0]
            return None
        return speaker_hz, semitone_shift(self._voice_hz, speaker_hz)
