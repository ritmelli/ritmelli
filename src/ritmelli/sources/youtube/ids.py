import hashlib
import re

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
LINK = re.compile(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})")
YOUTUBE = "Youtube"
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
    """These extractors of yt-dlp are of no site and take the id from the end of a
    link. Two links can end the same way, so that id carries a hash of the whole link.
    The app takes what has the form of a video id for a video of YouTube, so such an id
    of another site carries the name of the site.
    A video id has no ~, so the whole id never has the form of one."""
    if extractor in NAMED_BY_A_LINK:
        return f"{name}~{hashlib.sha256(link.encode()).hexdigest()[:8]}"
    if extractor not in (None, YOUTUBE) and VIDEO_ID.match(name):
        return f"{name}~{extractor}"
    return name
