"""Minimize the app window to the taskbar, as the minimize button of the Windows title
bar does. The page asks for it from its own button when the window has no Windows title
bar."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Role, command


@command(roles={Role.PC}, example=None)
@dataclass(frozen=True)
class MinimizeWindow(Command): ...
