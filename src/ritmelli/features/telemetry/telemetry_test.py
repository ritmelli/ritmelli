import pytest

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.features.telemetry.telemetry import Telemetry
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.ports.reports.effects import TakeBackCode
from ritmelli.storage.effects import SaveSettings
from ritmelli.testing import run, sent

YES, NO = (TelemetryState(choice, "2") for choice in ("on", "off"))


@pytest.mark.parametrize(
    ("before", "command", "saved", "first"),
    [
        (YES, Telemetry(on=True, text="1"), TelemetryState("on", "1"), ()),
        (NO, sent(Telemetry), TelemetryState("off", None), (TakeBackCode(),)),
        (TelemetryState(), Telemetry(on=False, text="2"), NO, (TakeBackCode(),)),
    ],
)
def test_the_choice_holds_and_is_saved_with_the_version_of_the_text_the_person_read(
    before: TelemetryState,
    command: Telemetry,
    saved: TelemetryState,
    first: tuple[Effect, ...],
) -> None:
    assert run(before, command) == Outcome(
        State().put(saved),
        effects=(
            *first,
            SaveSettings("telemetry.choice", saved.choice),
            SaveSettings("telemetry.text_version", saved.text_version),
        ),
    )
