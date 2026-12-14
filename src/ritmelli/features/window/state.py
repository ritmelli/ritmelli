from dataclasses import dataclass

from ritmelli.kernel import slice_


@slice_
@dataclass(frozen=True)
class WindowState:
    welcome_seen: bool = False
    closing: bool = False
    chromeless: bool = False
    maximized: bool = False
