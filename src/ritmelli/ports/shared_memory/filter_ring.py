from collections.abc import Callable

from ritmelli.audio.ring import Layout, Ring
from ritmelli.ports.shared_memory.run import open_mapped, tick_ms

OpenedRing = tuple[Ring, Callable[[], None]]


def opened_ring(layout: Layout) -> OpenedRing | None:
    return open_mapped(
        layout.map, layout.size, lambda memory: Ring(memory, layout, tick_ms)
    )
