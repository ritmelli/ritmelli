import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import NamedTuple, Self

import numpy as np
from numpy.typing import DTypeLike, NDArray

from ritmelli.audio.ring import RawVoiceState, Ring, between, laid_out

AREA: dict[str, DTypeLike] = {
    "magic": "<u4",
    "version": "<u4",
    "owner": "<u4",
    "written": "<i8",
}
BLOCK: dict[str, DTypeLike] = {
    "start": "<i8",
    "beat": "<i8",
    "permission": "<u4",
    "microphone": "<u4",
    "rate": "<u4",
    "frames": "<u4",
}


class Block(NamedTuple):
    start: int
    beat: int
    permission: int
    microphone: int
    rate: int
    frames: int

    @property
    def end(self) -> int:
        return self.start + self.frames


class RawLook(NamedTuple):
    """One look at the raw voice. `ring` is the one reading of the ring that chose the
    blocks, and the first three fields are of it. The rest is of the area: `source` is
    the copy of the filter that owns it, or 0 for none, and no `stranger` writes there.
    Not `whole`, the filter may have written over part of `pcm`, or counted back, or
    `pcm` has two rates."""

    permission: int
    target: int
    app_ms: int
    voice_ms: int
    source: tuple[int, ...]
    stranger: bool
    whole: bool
    rate: int
    pcm: NDArray[np.float32]
    ring: RawVoiceState


@dataclass
class AreaLayout:
    map: str
    magic: int
    version: int
    size: int
    area: np.dtype[np.void]

    @classmethod
    def parse(cls, text: str) -> Self:
        data = json.loads(text)
        numbers: dict[str, int] = data["constants"]
        block = laid_out(data["RawVoiceBlock"], BLOCK)
        vectors: dict[str, DTypeLike] = {
            "blocks": (block, numbers["RAW_VOICE_BLOCKS"]),
            "samples": ("<f4", numbers["RAW_VOICE_SAMPLES"]),
        }
        area = laid_out(data["RawVoiceArea"], AREA | vectors)
        return cls(data["map"], data["magic"], data["version"], area.itemsize, area)


class Area:
    """The raw voice from the area that only the filter writes, never from the ring.

    The filter waits for nobody, so a look checks after the copy how far it went, and
    leaves half of the samples for the block under way, which no count shows yet."""

    def __init__(
        self,
        memory: NDArray[np.uint8],
        layout: AreaLayout,
        ring: Ring,
        now_ms: Callable[[], int],
    ) -> None:
        record = memory.view(layout.area)
        found = int(record["magic"][0]), int(record["version"][0])
        if found != (layout.magic, layout.version):
            raise ValueError(
                f"the raw voice area has magic {found[0]:#x} and version {found[1]},"
                f" the layout {layout.magic:#x} and {layout.version}"
            )
        self._ring = ring
        self._now_ms = now_ms
        self._owner: NDArray[np.uint32] = record["owner"]
        self._blocks: NDArray[np.void] = record["blocks"][0]
        self._samples: NDArray[np.float32] = record["samples"][0]
        self._written: NDArray[np.int64] = record["written"]
        self._at = int(self._written[0])
        self._rate = 0

    def raw_voice(self) -> RawLook:
        app = self._ring.voice_state()
        start, self._at = self._at, int(self._written[0])
        limit = start + len(self._blocks)
        blocks = [self._block(count) for count in range(start, min(self._at, limit))]
        half = len(self._samples) // 2
        fits = sum(block.frames for block in blocks) <= half
        allowed = app.permission, app.target
        ours = [b for b in blocks if fits and (b.permission, b.microphone) == allowed]
        views = [v for b in ours for v in between(self._samples, b.start, b.end)]
        pcm = np.concatenate((self._samples[:0], *views))
        written = int(self._written[0])
        newest = self._block(written - 1)
        owner = int(self._owner[0])
        self._rate = ours[-1].rate if ours else self._rate
        voice_ms = self._now_ms() - newest.beat
        whole = (
            fits
            and start <= self._at <= written < limit
            and all(newest.end - block.start <= half for block in blocks)
            and all(block.rate == self._rate for block in ours)
        )
        return RawLook(*app[:3], voice_ms, (owner,), False, whole, self._rate, pcm, app)

    def _block(self, count: int) -> Block:
        return Block(*self._blocks[count % len(self._blocks)].item())
