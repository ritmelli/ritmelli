"""Whether the person lets the usage data and the error reports go out."""

from dataclasses import replace

from ritmelli.features.telemetry.state import TelemetryState


def started(telemetry: TelemetryState, refused: str | None, /) -> TelemetryState:
    """The choice the app opens with. refused is the version of the usage text the
    person refused in the setup. It counts only until the person answers in the app."""
    if telemetry.choice is not None or refused is None:
        return telemetry
    return replace(telemetry, choice="off", text_version=refused)
