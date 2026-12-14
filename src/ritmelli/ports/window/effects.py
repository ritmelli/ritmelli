from dataclasses import dataclass

from ritmelli.kernel import Effect, Event


@dataclass(frozen=True)
class RaiseWindow(Effect):
    pass


@dataclass(frozen=True)
class WindowRaised(Event):
    of: RaiseWindow


@dataclass(frozen=True)
class WindowMissing(Event):
    of: RaiseWindow
    reason: str


@dataclass(frozen=True)
class CloseWindow(Effect):
    pass


@dataclass(frozen=True)
class MinimizeWindow(Effect):
    """The app window goes down to the taskbar, as the minimize button of the Windows
    title bar does. A window not shown yet stays as it is."""


@dataclass(frozen=True)
class MaximizeWindow(Effect):
    """The app window fills the screen when on is True, as the maximize button of the
    Windows title bar does. When on is False, it takes the size it has when not
    maximized, as the restore button does. A window not shown yet stays as it is."""

    on: bool


@dataclass(frozen=True)
class WindowResized(Event, feature="window"):
    """The app window was maximized or left maximized: maximized says which."""

    maximized: bool


@dataclass(frozen=True)
class WindowShown(Event, feature="window"):
    """The app window's WebView2 started or failed to start: chromeless says whether
    the window has no Windows title bar, and maximized whether it is maximized."""

    chromeless: bool
    maximized: bool
