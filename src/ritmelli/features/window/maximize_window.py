"""Maximize the app window, or restore it to its size from before, as the maximize and
restore button of the Windows title bar does. The page asks for it from its own button
when the window has no Windows title bar. Asking again with the same on does not undo
the ask before, as a switch would."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Role, command


@command(roles={Role.PC}, example=None)
@dataclass(frozen=True)
class MaximizeWindow(Command):
    """on is true to maximize the window, and false to restore it."""

    on: bool
