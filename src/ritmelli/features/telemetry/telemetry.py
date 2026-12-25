"""Turn the usage data and the error reports on or off. The choice holds, and is saved
with the version of the usage text shown now. Nothing sends them yet.
See `server.py:2388-2396` of `v0.7.0` and `metricas.py:404-421` of `v0.7.0`."""

from dataclasses import dataclass, replace

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel import Command, Outcome, Result, Role, State, command
from ritmelli.storage.effects import SaveSettings

TEXT_VERSION = "2"


@command(roles={Role.PC}, example={"on": False})
@dataclass(frozen=True)
class Telemetry(Command):
    """on is true to allow sending them, false to refuse it.
    text is the version of the usage text the person read, and changes nothing yet."""

    on: bool
    text: str | None = None

    def apply(self, state: State, /) -> Outcome[Result]:
        choice = "on" if self.on else "off"
        chosen = replace(
            state[TelemetryState], choice=choice, text_version=TEXT_VERSION
        )
        return Outcome(
            state.put(chosen),
            effects=(
                SaveSettings("telemetry.choice", choice),
                SaveSettings("telemetry.text_version", TEXT_VERSION),
            ),
        )
