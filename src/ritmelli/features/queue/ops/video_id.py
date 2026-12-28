import re

VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
LINK = re.compile(
    rf"(?:[?&; ]v=|#!?v=|(?i:youtu\.be)/|shorts/|embed/)({VIDEO.pattern})"
)
ROUTE = re.compile(rf"/(live|v|e|embed|shorts)/({VIDEO.pattern})/?(?:[?&#]|$)")
GOOGLEAPIS = re.compile(r"(?i:https?://youtube\.googleapis\.com)/")
ADDRESS = re.compile(
    r"(?:(?:[^/]*\b(?i:https?):)?//)?(?:[^/?#]*(?a:[^\w/?#-]))?"
    r"(?i:youtube(?:kids|-nocookie)?\.com|youtu\.be)(?::\d+)?[/?#]"
)


def video_id(given: str, /) -> str | None:
    return video_target(given)[0]


def video_target(given: str, /) -> tuple[str | None, str | None]:
    """The ID to play, or the ID to match while playing the original link."""
    api = GOOGLEAPIS.match(given)
    address = api or ADDRESS.match(given)
    if address and not address[0].lower().endswith("youtu.be/"):
        fragment = given.partition("#/")[2]
        route = ROUTE.match(f"/{fragment}")
        if not route:
            if redirected := LINK.search(fragment):
                return redirected[1], None
            route = ROUTE.match(given, address.end() - 1)
        if route:
            direct = api or (
                "://" in address[0] and route[1] not in {"embed", "shorts"}
            )
            return (None, route[2]) if direct else (route[2], None)
    link = LINK.search(" ".join(filter(ADDRESS.match, given.split())))
    return (link[1] if link else given if VIDEO.fullmatch(given) else None), None
