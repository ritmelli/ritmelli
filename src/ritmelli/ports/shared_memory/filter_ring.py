from collections.abc import Callable

from ritmelli.audio.ring import Layout, Ring
from ritmelli.ports.shared_memory.run import open_mapped, tick_ms

OpenedRing = tuple[Ring, Callable[[], None]]


def opened_ring(layout: Layout) -> OpenedRing | None:
    return open_mapped(
        layout.map, layout.size, lambda memory: Ring(memory, layout, tick_ms)
    )


def effect_unanswered(layout: Layout) -> bool:
    """Whether no filter answered the last voice effect in the ring. The ring is mapped
    for this read alone: the sound thread can close its own at any moment."""
    opened = open_mapped(
        layout.map, layout.size, lambda memory: memory.view(layout.ring)
    )
    if opened is None:
        return False
    ring, close = opened
    unanswered = bool(ring["preset_seq"][0] != ring["preset_feito"][0])
    close()
    return unanswered
