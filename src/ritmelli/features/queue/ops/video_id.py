import re

VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
LINK = re.compile(
    rf"(?:[?&; ]v=|#!?v=|(?i:youtu\.be)/|shorts/|embed/)({VIDEO.pattern})"
)
ROUTE = re.compile(
    rf"/(?:[^/]*#/)?(live|v|e|embed|shorts)/({VIDEO.pattern})/?(?:[?&#]|$)"
)
GOOGLEAPIS = re.compile(r"(?i:https?://youtube\.googleapis\.com)/")
ADDRESS = re.compile(
    r"(?:[^/]*//)?(?:[^/?#]*(?a:[^\w/?#-]))?"
    r"(?i:youtube(?:kids|-nocookie)?\.com|youtu\.be)(?::\d+)?[/?#]"
)


def video_id(given: str, /) -> str | None:
    if direct_id(given):
        return None
    links = " ".join(filter(ADDRESS.match, given.split()))
    link = LINK.search(links.partition("#/")[2]) or LINK.search(links)
    return link[1] if link else given if VIDEO.fullmatch(given) else None


def direct_id(given: str, /) -> str | None:
    api = GOOGLEAPIS.match(given)
    address = api or ADDRESS.match(given)
    link = address and ROUTE.match(given, address.end() - 1)
    return link[2] if link and (api or link[1] not in {"embed", "shorts"}) else None
