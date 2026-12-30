from ritmelli.features.queue.ops.another_song import another_song
from ritmelli.sources.effects import Resolve, Resolved

LINK = "youtube:https://example.com/two"


def test_only_the_link_of_a_record_can_give_another_song_than_its_own() -> None:
    ids = ("other", "two", None)
    other, *same = [Resolved(Resolve(LINK), "https://a", each) for each in ids]
    video = Resolved(Resolve("youtube:abcdefghijk"), "https://a", "abcdefghijk")
    assert another_song("shelf:two", other) and not another_song(LINK, other)
    assert not any(another_song("shelf:two", each) for each in (*same, video))
