from ritmelli.features.library.state import Record
from ritmelli.features.queue.ops.video_id import VIDEO

OF_AN_ADDRESS = frozenset("/:@\\")


def _can_be_an_address(channel: str, /) -> bool:
    one_word = len(channel.split()) < 2
    capital = any(map(str.isupper, channel))
    host = one_word and ("." in channel or not capital)
    return host or not OF_AN_ADDRESS.isdisjoint(channel)


def to_confirm(record: Record, /) -> str | None:
    """The ref of the video to ask YouTube about, or None for a record that is sure or
    whose id must not leave the PC: the id of an old record can be the name of a private
    file, and its channel is then most often the host of the link, or none."""
    video = record.youtube_id or ""
    if record.from_youtube or not VIDEO.fullmatch(video):
        return None
    return None if _can_be_an_address(record.channel or "") else f"youtube:{video}"
