import hashlib
import re

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE = "Youtube"
LINK = re.compile(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})")
NAMED_BY_A_LINK = (
    "Generic",
    "HTML5MediaEmbed",
    "WordpressMiniAudioPlayerEmbed",
    "WordpressPlaylistEmbed",
)


def thumb(video: str) -> str:
    return f"https://i.ytimg.com/vi/{video}/mqdefault.jpg"


def target(text: str) -> str:
    if VIDEO_ID.match(text):
        return f"https://www.youtube.com/watch?v={text}"
    if text.startswith(("http://", "https://")):
        return text
    raise ValueError("not a video id or a link")


def video_id(text: str) -> str:
    if VIDEO_ID.match(text):
        return text
    if found := LINK.search(text):
        return found[1]
    raise ValueError("not a YouTube video id")


def id_of(name: str, extractor: str | None, link: str) -> str:
    """The extractors of NAMED_BY_A_LINK are of no site and take the id from the end
    of a link. Two links can end the same way, so that id carries a hash of the whole
    link. An id of another site with the form of a video id carries the name of its
    extractor. A video id has no ~, so neither has the form of one."""
    if extractor in NAMED_BY_A_LINK:
        return f"{name}~{hashlib.sha256(link.encode()).hexdigest()[:8]}"
    if extractor != YOUTUBE and VIDEO_ID.match(name):
        return f"{name}~{extractor}"
    return name
