import pytest

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.features.telemetry.telemetry import Telemetry
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import SaveSettings
from ritmelli.testing import run, sent


@pytest.mark.parametrize(
    ("start", "command", "saved"),
    [
        (
            TelemetryState("off", "2"),
            Telemetry(on=True, text="1"),
            TelemetryState("on", "1"),
        ),
        (TelemetryState("on", "2"), sent(Telemetry), TelemetryState("off", None)),
    ],
)
def test_the_choice_holds_and_is_saved_with_the_version_of_the_text_the_person_read(
    start: TelemetryState, command: Telemetry, saved: TelemetryState
) -> None:
    assert run(start, command) == Outcome(
        State().put(saved),
        effects=(
            SaveSettings("telemetry.choice", saved.choice),
            SaveSettings("telemetry.text_version", saved.text_version),
        ),
    )
