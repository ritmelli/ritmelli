import re

VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
LINK = re.compile(
    rf"(?:[?&; ]v=|#!?v=|(?i:youtu\.be)/|shorts/|embed/)({VIDEO.pattern})"
)
ROUTE = re.compile(rf'/(live|v|e|embed|shorts)/({VIDEO.pattern})/?(?:[?&;#"]|$)')
QUERY = re.compile(rf"(?:^|[&;])v=({VIDEO.pattern})")
WATCH = re.compile(r"/watch(?:/|\.php|_popup)?\?")
GOOGLEAPIS = re.compile(r"(?i:https?://youtube\.googleapis\.com)/")
ADDRESS = re.compile(
    r"(?:(?:[^/]*(?a:\b)(?i:https?):)?//)?(?:[^/?#]*(?a:[^\w/?#-]))?"
    r"(?i:youtube(?:kids|-nocookie)?\.com|youtu\.be)(?::\d+)?[/?#]"
)


def video_id(given: str, /) -> str | None:
    return video_target(given)[0]


def video_target(given: str, /) -> tuple[str | None, str | None]:
    """The ID to play, or the ID to match while playing the original link."""
    for word in given.split():
        api = GOOGLEAPIS.match(word)
        address = api or ADDRESS.match(word)
        if not address:
            continue
        path, _, fragment = word[address.end() - 1 :].partition("#")
        if address[0].lower().endswith("youtu.be/"):
            if short := VIDEO.match(path, 1):
                return short[0], None
        else:
            if WATCH.match(fragment):
                if redirected := QUERY.search(fragment.partition("?")[2]):
                    return redirected[1], None
            if route := ROUTE.match(fragment) or ROUTE.match(path):
                direct = api or (
                    "://" in address[0] and route[1] not in {"embed", "shorts"}
                )
                return (
                    (None, route[2]) if direct and word == given else (route[2], None)
                )
        if watch := QUERY.search(path.partition("?")[2]) or QUERY.search(
            fragment.removeprefix("!")
        ):
            return watch[1], None
    return (given if VIDEO.fullmatch(given) else None), None
