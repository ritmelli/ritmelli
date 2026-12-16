from collections.abc import Callable
from typing import Self

class Event:
    def __iadd__(self, handler: Callable[[], object], /) -> Self: ...

class Events:
    before_show: Event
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

class CoreWebView2Settings:
    IsNonClientRegionSupportEnabled: bool

class WebView2Core:
    Settings: CoreWebView2Settings

class InitializationCompleted:
    def __iadd__(self, handler: Callable[[object, object], object], /) -> Self: ...

class WebView2:
    CoreWebView2: WebView2Core
    CoreWebView2InitializationCompleted: InitializationCompleted

class Browser:
    webview: WebView2

class Form:
    Handle: IntPtr
    Bounds: Rectangle
    RestoreBounds: Rectangle
    WindowState: object
    browser: Browser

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
