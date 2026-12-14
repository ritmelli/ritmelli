import pytest

from ritmelli.features.library.ops.icon import icon
from ritmelli.kernel import Rejected


@pytest.mark.parametrize(
    ("given", "after"),
    [("", None), ("air-horn-and-a-long-tail", "air-horn-and-a-long-tail")],
)
def test_an_empty_name_is_the_default_and_a_name_of_24_characters_replaces_it(
    given: str, after: str | None
) -> None:
    assert icon(given, "bell") == after


@pytest.mark.parametrize("given", ["-bell", "Bell", "air-Horn", "a" * 25])
def test_a_leading_hyphen_a_capital_or_a_25th_character_refuses(given: str) -> None:
    assert icon(given, "bell") == Rejected("library.bad_icon")
