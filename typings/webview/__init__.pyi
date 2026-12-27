from collections.abc import Callable
from typing import Self

class Event:
    def __iadd__(self, handler: Callable[[], object], /) -> Self: ...

class DotNetEvent[Args]:
    def __iadd__(self, handler: Callable[[object, Args], object], /) -> Self: ...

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

class DotNetException(Exception):
    HResult: int

class CoreWebView2InitializationCompletedEventArgs:
    InitializationException: DotNetException | None

class CoreWebView2ProcessFailedEventArgs:
    ProcessFailedKind: object
    ExitCode: int

class WebView2Core:
    Settings: CoreWebView2Settings
    ProcessFailed: DotNetEvent[CoreWebView2ProcessFailedEventArgs]

class WebView2:
    Handle: IntPtr
    CoreWebView2: WebView2Core
    CoreWebView2InitializationCompleted: DotNetEvent[
        CoreWebView2InitializationCompletedEventArgs
    ]
    def EnsureCoreWebView2Async(self, environment: None, /) -> object: ...

class Browser:
    webview: WebView2

class FormClosedEventArgs:
    CloseReason: object

class Form:
    Handle: IntPtr
    Bounds: Rectangle
    RestoreBounds: Rectangle
    WindowState: object
    browser: Browser
    FormClosed: DotNetEvent[FormClosedEventArgs]
    def SetBounds(self, x: int, y: int, width: int, height: int) -> None: ...

class Window:
    events: Events
    native: Form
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
