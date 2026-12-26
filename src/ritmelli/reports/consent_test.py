from datetime import UTC, datetime
from pathlib import Path

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.machine.setup_choice import Refusal
from ritmelli.reports.consent import TEXTS, started, text
from ritmelli.transports.screen import ui_folder

ASKS = TelemetryState()
MARCH = datetime(2026, 3, 1, tzinfo=UTC)
APRIL = datetime(2026, 4, 1, tzinfo=UTC)
MAY = datetime(2026, 5, 1, tzinfo=UTC)


def on(version: str | None) -> TelemetryState:
    return TelemetryState("on", version)


def off(version: str) -> TelemetryState:
    return TelemetryState("off", version)


def test_a_refusal_in_the_setup_counts_while_the_app_has_no_answer() -> None:
    for version in ("1", "2", "3"):
        assert started(ASKS, Refusal(version, None), "3", None) == off(version)
    assert started(ASKS, None, "3", None) == ASKS


def test_a_no_in_the_app_stays_a_no_whatever_the_setup_says() -> None:
    for refused in (None, Refusal("2", None), Refusal("3", MARCH)):
        assert started(off("3"), refused, "3", None) == off("3")


def test_over_a_yes_to_an_older_text_only_a_refusal_of_a_newer_one_counts() -> None:
    for yes in (on("2"), on(None), on("usage.version")):
        assert started(yes, Refusal("3", MARCH), "3", APRIL) == off("3")
        assert started(yes, Refusal("2", None), "3", None) == yes
        assert started(yes, None, "3", None) == yes


def test_between_a_yes_and_a_refusal_of_a_text_that_sends_the_newest_counts() -> None:
    assert started(on("3"), Refusal("3", MAY), "3", APRIL) == off("3")
    for earlier in (MARCH, APRIL, None):
        assert started(on("3"), Refusal("3", earlier), "3", APRIL) == on("3")


def test_a_yes_that_lost_its_code_asks_again_unless_the_setup_refused_it() -> None:
    assert started(on("3"), None, "3", None) == ASKS
    assert started(on("3"), Refusal("2", None), "3", None) == ASKS
    assert started(on("3"), Refusal("3", MARCH), "3", None) == off("3")
    assert started(on("2"), None, "2", None) == on("2")


def test_the_version_of_the_text_is_what_its_file_says_or_none(tmp_path: Path) -> None:
    assert (ui_folder() / TEXTS).is_file()
    assert text(tmp_path) is None
    file = tmp_path / TEXTS
    file.parent.mkdir(parents=True)
    for crooked in (
        "usage.version =",
        '"usage.title" = 3',
        '"usage.version" = 3',
        '"usage.version" = {en = "3", pt = "7"}',
        '"usage.version" = {en = "3", pt = "2"}',
        '"usage.version" = {en = "2", pt = "3"}',
        '"usage.version" = {en = "3"}',
        '"usage.version" = {pt = "3"}',
        '"usage.version" = {en = 3, pt = 3}',
    ):
        file.write_text(crooked, encoding="utf-8")
        assert text(tmp_path) is None
    file.write_text('["usage.version"]\nen = "3"\npt = "3"\n', encoding="utf-8")
    assert text(tmp_path) == "3"
