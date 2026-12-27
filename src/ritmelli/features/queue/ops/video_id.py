import re

VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
LINK = re.compile(r"(?:v=|(?i:youtu\.be)/|shorts/|embed/)([A-Za-z0-9_-]{11})")
LIVE = re.compile(rf"/live/({VIDEO.pattern})/?(?:[?#]|$)")
ADDRESS = re.compile(
    r"(?:[^/]*//)?(?:[^/?#]*(?a:[^\w/?#-]))?"
    r"(?i:youtube(?:kids|-nocookie)?\.com|youtu\.be)(?::\d+)?[/?#]"
)


def video_id(given: str, /) -> str | None:
    link = LINK.search(" ".join(filter(ADDRESS.match, given.split())))
    return link[1] if link else given if VIDEO.fullmatch(given) else None


def live_id(given: str, /) -> str | None:
    address = ADDRESS.match(given)
    link = address and LIVE.match(given, address.end() - 1)
    return link[1] if link else None
