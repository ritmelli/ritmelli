import hashlib
import re

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
LINK = re.compile(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})")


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
    """The generic extractor of yt-dlp gives the name of the file as the id, and two
    links can share a name, so that id carries a hash of the whole link. No name makes
    it a video id, because a video id has no ~."""
    if extractor != "Generic":
        return name
    return f"{name}~{hashlib.sha256(link.encode()).hexdigest()[:8]}"
