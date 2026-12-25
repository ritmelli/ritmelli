"""List the last reports that left the PC and the ones still waiting to leave. The reply
holds them in `reports`, each with its `id`, `at`, when it was kept or left, `sent`,
whether it left, and `text`, its JSON."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Role, command


@command(roles={Role.PC}, example=None)
@dataclass(frozen=True)
class ListReports(Command): ...
