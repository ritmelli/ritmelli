import re

VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
LINK = re.compile(
    r"(?:[^/]*//)?(?:[^/?#]*[^\w/?#-])?"
    r"(?=(?:youtu\.be|youtube(?:(?:kids|-nocookie)?\.com|\.googleapis\.com))(?::\d+)?[/?#])"
    r"(?:(?:youtu\.be(?::\d+)?/+|[^/?#]+(?:/*(?:\?[^#]*)?#!?(?=/))?/*"
    r"(?:(?:v|e|embed|live|shorts)/(?!videoseries|live_stream)"
    r"|(?:(?:watch|movie|playlist)(?:_popup)?(?:\.php)?/?)?"
    r"(?:\?|#(?!!?/)!?)(?:.*?[&;])??v=))([\w-]{11}))?",
    re.ASCII | re.IGNORECASE,
)


def video_id(given: str, /) -> str | None:
    links = filter(None, map(LINK.match, given.split()))
    alone = given if VIDEO.fullmatch(given) else None
    return next((link[1] for link in links if link[1]), alone)
