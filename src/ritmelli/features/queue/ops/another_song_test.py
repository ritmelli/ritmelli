from ritmelli.features.queue.ops.another_song import another_song
from ritmelli.sources.effects import Resolve, Resolved

LINK = "youtube:https://example.com/two"


def test_only_the_link_of_a_record_can_give_another_song_than_its_own() -> None:
    cases = (
        ("shelf:two", LINK, "other", True),
        ("shelf:two", LINK, "two", False),
        ("shelf:two", LINK, None, False),
        ("shelf:two", "youtube:abcdefghijk", "abcdefghijk", False),
        (LINK, LINK, "two", False),
    )
    for ref, asked, given, another in cases:
        found = Resolved(Resolve(asked), "https://a", given)
        assert another_song(ref, found) is another
