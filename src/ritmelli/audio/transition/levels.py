from bisect import bisect_left
from itertools import batched, groupby

import numpy as np

from ritmelli.audio.feeder import Kept
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.transition.ending import BlockLevels
from ritmelli.audio.transition.tuning import LEVELS_MAX


def second(kept: Kept, block: int) -> float:
    if kept.stream_end is not None and block == len(kept.blocks):
        return kept.stream_end
    read, bent = kept.first + block, kept.bent
    if bent is None or read < bent[0]:
        return kept.seconds + read * BLOCK / RATE
    last = min(read - bent[0], len(bent[1]) - 1)
    return bent[1][last] + (read - bent[0] - last) * BLOCK / RATE


def block_at(kept: Kept, seconds: float) -> int:
    bent = kept.bent
    if bent is None or seconds < bent[1][0]:
        return round((seconds - kept.seconds) * RATE / BLOCK) - kept.first
    near = bisect_left(bent[1], seconds - BLOCK / RATE / 2)
    if near == len(bent[1]):
        near += round((seconds - bent[1][-1]) * RATE / BLOCK) - 1
    return bent[0] + near - kept.first


def levels(kept: Kept) -> BlockLevels:
    first = max(0, len(kept.blocks) - int(LEVELS_MAX))
    per_second = RATE // BLOCK
    measured: list[tuple[float, int, float]] = []
    for frames, blocks in groupby(kept.blocks[first:], key=len):
        for batch in batched(blocks, per_second):
            audio = np.array(batch)
            np.square(audio, out=audio)
            rms = np.sqrt(audio.mean(axis=(1, 2)))
            for value in rms:
                measured.append(
                    (second(kept, first + len(measured)), frames, float(value))
                )
    return measured
