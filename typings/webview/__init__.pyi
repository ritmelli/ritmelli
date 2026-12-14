from collections.abc import Callable
from typing import Self

class Event:
    def __iadd__(self, handler: Callable[[], object], /) -> Self: ...

class Events:
    shown: Event
    maximized: Event
    restored: Event
    closing: Event
    closed: Event

class IntPtr:
    def ToInt64(self) -> int: ...

class Rectangle:
    X: int
    Y: int
    Width: int
    Height: int

class Form:
    Handle: IntPtr
    RestoreBounds: Rectangle

class Window:
    events: Events
    native: Form
    @property
    def width(self) -> int: ...
    @property
    def height(self) -> int: ...
    @property
    def x(self) -> int: ...
    @property
    def y(self) -> int: ...
    def minimize(self) -> None: ...
    def maximize(self) -> None: ...
    def restore(self) -> None: ...
    def show(self) -> None: ...
    def destroy(self) -> None: ...

def create_window(
    title: str,
    url: str,
    *,
    width: int,
    height: int,
    x: int | None,
    y: int | None,
    min_size: tuple[int, int],
    maximized: bool,
    background_color: str,
    text_select: bool,
    zoomable: bool,
) -> Window: ...
def start(*, gui: str, private_mode: bool, storage_path: str) -> None: ...
