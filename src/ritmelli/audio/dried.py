import math

from ritmelli import diagnostics
from ritmelli.audio.messages import BLOCK, RATE, DryOut
from ritmelli.audio.tuning import DRIED_WINDOW_S, HEADROOM_BLOCKS

PLAYING = ("playing", "planning", "overlap")


def late_blocks(dry_out: DryOut) -> int:
    if dry_out.state not in PLAYING:
        return 0
    lap_blocks = dry_out.lap_ms * RATE / BLOCK / 1000
    return max(math.ceil(lap_blocks - (HEADROOM_BLOCKS - 1)), 0)


def record(dry_out: DryOut, **rest: float) -> None:
    diagnostics.health(
        "sound.dried",
        opens=False,
        lap_seconds=dry_out.lap_ms / 1000,
        readers=dry_out.readers,
        in_a_transition=dry_out.state != "playing",
        **rest,
    )


class Dried:
    def __init__(self) -> None:
        self._until: float | None = None
        self._others: list[DryOut] = []

    def add(self, dry_out: DryOut) -> None:
        if not late_blocks(dry_out):
            return
        self.tell(dry_out.at)
        if self._until is None:
            self._until = dry_out.at + DRIED_WINDOW_S
            record(dry_out)
        else:
            self._others.append(dry_out)

    def tell(self, now: float) -> None:
        if self._until is None or now < self._until:
            return
        others, self._others, self._until = self._others, [], None
        if others:
            worst = max(others, key=lambda each: each.lap_ms)
            record(worst, over=1, more=len(others))
