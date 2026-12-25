import pytest

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.reports.consent import started


def test_a_refusal_in_the_setup_counts_while_the_app_has_no_answer() -> None:
    assert started(TelemetryState(), "2") == TelemetryState("off", "2")


@pytest.mark.parametrize(
    ("answered", "refused"),
    [
        (TelemetryState(), None),
        (TelemetryState("on", "1"), "2"),
        (TelemetryState("off", "1"), "2"),
    ],
)
def test_with_no_refusal_or_with_an_answer_in_the_app_the_choice_stays(
    answered: TelemetryState, refused: str | None
) -> None:
    assert started(answered, refused) == answered
