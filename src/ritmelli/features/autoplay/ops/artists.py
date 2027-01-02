import re
import unicodedata

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.state import Entry

SEPARATOR = re.compile(
    r",|&|\+|/|\s(?:x|e|y|and|feat\.?|ft\.?|featuring|with|part\.?)\s"
)


def without_topic(channel: str, /) -> str:
    return re.sub(r"\s-\stopic$", "", channel.strip(), flags=re.IGNORECASE)


def _folded(text: str, /) -> str:
    return unicodedata.normalize("NFKD", text.lower())


def artists(item: Entry | Track, /) -> frozenset[str]:
    title = _folded(item.title)
    upload = isinstance(item, Entry) and item.kind == "upload"
    names = [] if upload else [_folded(item.channel or "")]
    parts = re.split(r"\s[-\u2012\u2013\u2014]\s", title, maxsplit=1)
    if len(parts) == 2:
        names.append(parts[0])
    names += re.findall(r"[(\[](?:feat\.?|ft\.?|featuring|with)\s+([^)\]]+)", title)
    names += re.findall(r"\s(?:feat\.|ft\.|featuring)\s+([^(\[]+)", title)
    found: set[str] = set()
    for name in names:
        bare = re.sub(r"[(\[].*?[)\]]", " ", without_topic(name))
        for each in SEPARATOR.split(bare):
            word = re.sub(r"vevo$", "", re.sub(r"[^a-z0-9]", "", each))
            if len(word) >= 2:
                found.add(word)
    return frozenset(found)
