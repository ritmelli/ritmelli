import re

VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
LINK = re.compile(r"(?:v=|(?i:youtu\.be)/|shorts/|embed/)([A-Za-z0-9_-]{11})")
DIRECT = re.compile(rf"/(?:#/)?(?:live|v|e)/({VIDEO.pattern})/?(?:[?&#]|$)")
GOOGLEAPIS = re.compile(r"(?i:https?://youtube\.googleapis\.com)/")
ADDRESS = re.compile(
    r"(?:[^/]*//)?(?:[^/?#]*(?a:[^\w/?#-]))?"
    r"(?i:youtube(?:kids|-nocookie)?\.com|youtu\.be)(?::\d+)?[/?#]"
)


def video_id(given: str, /) -> str | None:
    if direct_id(given):
        return None
    link = LINK.search(" ".join(filter(ADDRESS.match, given.split())))
    return link[1] if link else given if VIDEO.fullmatch(given) else None


def direct_id(given: str, /) -> str | None:
    address = ADDRESS.match(given) or GOOGLEAPIS.match(given)
    link = address and DIRECT.match(given, address.end() - 1)
    return link[1] if link else None
