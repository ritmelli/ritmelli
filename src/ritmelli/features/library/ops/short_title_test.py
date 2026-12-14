import pytest

from ritmelli.features.library.ops.short_title import short_title


@pytest.mark.parametrize(
    ("given", "after"), [(None, "Horn"), ("  ", None), (" Tusk ", "Tusk")]
)
def test_none_keeps_the_short_title_a_blank_one_clears_it_and_a_text_replaces_it(
    given: str | None, after: str | None
) -> None:
    assert short_title(given, "Horn") == after
