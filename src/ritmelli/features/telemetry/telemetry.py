"""Turn the usage data and the error reports on or off. The choice holds, and is saved
with the version of the usage text the person read. A no first takes back the
installation code, or the reports that carry it when the disk keeps that code, so no
choice after it is saved with both there. Nothing sends them yet.
See `server.py:2388-2396` of `v0.7.0` and `metricas.py:404-421` of `v0.7.0`."""

from dataclasses import dataclass, replace

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel import Command, Outcome, Result, Role, State, command
from ritmelli.ports.reports.effects import TakeBackCode
from ritmelli.storage.effects import SaveSettings


@command(roles={Role.PC}, example={"on": False})
@dataclass(frozen=True)
class Telemetry(Command):
    """on is true to allow sending them, false to refuse it.
    text is the version of the usage text the person read. Without it, the choice is
    saved with no version."""

    on: bool
    text: str | None = None

    def apply(self, state: State, /) -> Outcome[Result]:
        choice = "on" if self.on else "off"
        chosen = replace(state[TelemetryState], choice=choice, text_version=self.text)
        saves = (
            SaveSettings("telemetry.choice", choice),
            SaveSettings("telemetry.text_version", self.text),
        )
        effects = saves if self.on else (TakeBackCode(), *saves)
        return Outcome(state.put(chosen), effects=effects)
