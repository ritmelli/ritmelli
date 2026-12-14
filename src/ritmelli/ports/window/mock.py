from ritmelli.kernel import Emit, runs
from ritmelli.ports.window.effects import (
    CloseWindow,
    MaximizeWindow,
    MinimizeWindow,
    RaiseWindow,
    WindowRaised,
    WindowResized,
)

closes: list[CloseWindow] = []
minimizes: list[MinimizeWindow] = []


@runs(RaiseWindow, rail="general")
def raise_window(effect: RaiseWindow, emit: Emit, /) -> None:
    emit(WindowRaised(effect))


@runs(CloseWindow, rail="general")
def close_window(effect: CloseWindow, _emit: Emit, /) -> None:
    closes.append(effect)


@runs(MinimizeWindow, rail="general")
def minimize_window(effect: MinimizeWindow, _emit: Emit, /) -> None:
    minimizes.append(effect)


@runs(MaximizeWindow, rail="general")
def maximize_window(effect: MaximizeWindow, emit: Emit, /) -> None:
    emit(WindowResized(effect.on))
