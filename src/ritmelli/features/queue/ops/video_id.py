import re

VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
LINK = re.compile(
    r"(?:[^/]*//)?(?:[^/?#]*[^\w/?#-])?"
    r"(?=(?:youtube(?:kids|-nocookie|\.googleapis)?\.com|youtu\.be)(?::\d+)?[/?#])"
    r"(?!.*/(?:videoseries|live_stream))"
    r"(?:[^/]+/(?:v|e|live)/|.*?(?:(?:\b|%[\da-f]+)v=|youtu\.be/|shorts/|embed/))"
    r"([\w-]{11})",
    re.ASCII | re.IGNORECASE,
)


def video_id(given: str, /) -> str | None:
    links = filter(None, map(LINK.match, given.split()))
    alone = given if VIDEO.fullmatch(given) else None
    return next((link[1] for link in links), alone)
