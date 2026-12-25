"""Freeze a report of the app as it is now, for the person to read first. Nothing leaves
the PC here. The reply holds its `id` and its `text`, the JSON that would leave."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Role, command


@command(roles={Role.PC}, example=None)
@dataclass(frozen=True)
class DraftReport(Command): ...
