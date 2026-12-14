import pytest

from ritmelli.features.library.ops.icon import icon
from ritmelli.kernel import Rejected


@pytest.mark.parametrize(
    ("given", "after"), [(None, "bell"), ("", None), ("air-horn", "air-horn")]
)
def test_none_keeps_the_icon_an_empty_one_is_the_default_and_a_name_replaces_it(
    given: str | None, after: str | None
) -> None:
    assert icon(given, "bell") == after


@pytest.mark.parametrize("given", ["icons/bell", "Bell", "a" * 25])
def test_a_name_with_another_character_or_past_24_characters_refuses(
    given: str,
) -> None:
    assert icon(given, "bell") == Rejected("library.bad_icon")
