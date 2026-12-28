import re

VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
LINK = re.compile(
    rf"(?:[?&; ]v=|#!?v=|(?i:youtu\.be)/|shorts/|embed/)({VIDEO.pattern})"
)
ADDRESS = re.compile(
    r"^(?:(?:[^/]*\bhttps?:)?//)?(?:[^/?#]*[^\w/?#-])?"
    r"(?:youtube(?:kids|-nocookie)?\.com|(youtu\.be))(?::\d+)?(?=[/?#])"
    r"|^https?://(youtube\.googleapis\.com)(?=/)",
    re.ASCII | re.IGNORECASE,
)
QUERY = rf"(?:[^#]*?[&;])?v=({VIDEO.pattern})"
ROUTES = (
    re.compile(rf"^youtu\.be/({VIDEO.pattern})"),
    re.compile(rf"^[^#]*#/(?:watch(?:/|\.php|_popup)?)?\?{QUERY}"),
    re.compile(
        rf'^(?:[^#]*#)?/(live|v|e|embed|shorts)/({VIDEO.pattern})/?(?:[?&;#"]|$)'
    ),
    re.compile(rf"^[^?#]*\?{QUERY}"),
    re.compile(rf"^[^#]*#!?{QUERY}"),
)


def normalize_scheme(given: str, /) -> str:
    return re.sub(r"^https?://", lambda m: m[0].lower(), given, flags=re.IGNORECASE)


def video_id(given: str, /) -> str | None:
    return video_target(given)[0]


def video_target(given: str, /) -> tuple[str | None, str | None]:
    """The ID to play, or the ID to match while playing the original link."""
    for word in given.split():
        if not (address := ADDRESS.match(word)):
            continue
        path = (address[1] or "").lower() + word[address.end() :]
        for route in ROUTES:
            if found := route.match(path):
                *kind, video = found.groups()
                direct = kind and (address[2] or kind[0] not in {"embed", "shorts"})
                if direct and "://" in address[0] and word == given:
                    return None, video
                return video, None
    return (given if VIDEO.fullmatch(given) else None), None


def target_of(ref: str, /) -> str:
    given = ref.removeprefix("youtube:")
    video, direct = video_target(given)
    return video or direct or given


def same_video(left: str, right: str, /) -> bool:
    return target_of(left) == target_of(right)
