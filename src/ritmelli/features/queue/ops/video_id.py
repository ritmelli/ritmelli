import re

VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
LINK = re.compile(r"(?:v=|(?i:youtu\.be)/|shorts/|embed/)([A-Za-z0-9_-]{11})")
ADDRESS = re.compile(
    r"(?:^|\s)(?:[^\s/]*//)?(?=(?:[^\s/?#]*(?!\s)(?a:[^\w/?#-]))?"
    r"(?i:youtube(?:kids|-nocookie)?\.com|youtu\.be)(?::\d+)?[/?#])(\S*)"
)


def video_id(given: str, /) -> str | None:
    links = (LINK.search(address) for address in ADDRESS.findall(given))
    bare = given if VIDEO.fullmatch(given) else None
    return next((link[1] for link in links if link), bare)
