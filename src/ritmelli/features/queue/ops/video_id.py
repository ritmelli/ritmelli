import re

VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
START = r"(?:[^\s/]*//)?(?:[^\s/?#]*(?a:[^\w/?#-]))?"
SITE = r"youtube(?:(?:kids|-nocookie)?\.com|\.googleapis\.com)"
PORT = r"(?::\d+)?"
LINK = re.compile(
    rf"(?:v=|(?i:youtu\.be)/|(?:shorts/|embed/|(?<!\S){START}(?i:{SITE}){PORT}/"
    r"(?:v|e|live)/)(?!videoseries|live_stream))([A-Za-z0-9_-]{11})"
)
ADDRESS = re.compile(rf"{START}(?i:{SITE}|youtu\.be){PORT}[/?#]")


def video_id(given: str, /) -> str | None:
    link = LINK.search(" ".join(filter(ADDRESS.match, given.split())))
    return link[1] if link else given if VIDEO.fullmatch(given) else None
