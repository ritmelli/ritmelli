import pytest

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.features.telemetry.telemetry import Telemetry
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.ports.reports.effects import TakeBackCode
from ritmelli.storage.effects import SaveSettings
from ritmelli.testing import run, sent


@pytest.mark.parametrize(
    ("command", "saved", "first"),
    [
        (Telemetry(on=True, text="1"), TelemetryState("on", "1"), ()),
        (sent(Telemetry), TelemetryState("off", None), (TakeBackCode(),)),
    ],
)
def test_the_choice_holds_and_is_saved_with_the_version_of_the_text_the_person_read(
    command: Telemetry, saved: TelemetryState, first: tuple[Effect, ...]
) -> None:
    assert run(TelemetryState("on", "2"), command) == Outcome(
        State().put(saved),
        effects=(
            *first,
            SaveSettings("telemetry.choice", saved.choice),
            SaveSettings("telemetry.text_version", saved.text_version),
        ),
    )
