"""Minimize the app window to the taskbar, as the minimize button of the Windows title
bar does. The page asks for it from its own button when the window has no Windows title
bar."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Outcome, Result, Role, State, command
from ritmelli.ports.window import effects as window


@command(roles={Role.PC}, example={})
@dataclass(frozen=True)
class MinimizeWindow(Command):
    def apply(self, state: State, /) -> Outcome[Result]:
        return Outcome(state, effects=(window.MinimizeWindow(),))
