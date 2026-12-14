"""Maximize the app window, or restore it to its size from before, as the maximize and
restore button of the Windows title bar does. The page asks for it from its own button
when the window has no Windows title bar. Asking again with the same on does not undo
the ask before, as a switch would. The reply does not wait for the window: maximized
changes only when the window says it was maximized or restored."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Outcome, Result, Role, State, command
from ritmelli.ports.window import effects as window


@command(roles={Role.PC}, example={"on": True})
@dataclass(frozen=True)
class MaximizeWindow(Command):
    """on is true to maximize the window, and false to restore it."""

    on: bool

    def apply(self, state: State, /) -> Outcome[Result]:
        return Outcome(state, effects=(window.MaximizeWindow(self.on),))
