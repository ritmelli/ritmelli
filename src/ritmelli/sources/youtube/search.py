from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import quote

from ritmelli.kernel import Constant
from ritmelli.sources.youtube import client, ids

HEADROOM = Constant(
    8, "results", why="Channels and playlists take places on the page, then leave."
)


def search(text: str, count: int, start: int) -> list[dict[str, str | float | None]]:
    chosen = client.options() | {"extract_flat": "in_playlist", "noplaylist": True}
    link = ids.LINK.search(text)
    if link is None:
        chosen["playlistend"] = start + count + int(HEADROOM)
        page = f"https://www.youtube.com/results?search_query={quote(text)}"
        return _hits(_info(chosen, page)["entries"])[start : start + count]
    if start:
        return []
    return _hits([_info(chosen, ids.target(link[1]))])


def _info(chosen: Mapping[str, Any], url: str) -> dict[str, Any]:
    return client.trimmed(client.ydl(chosen).extract_info(url, download=False))


def _hits(
    entries: Iterable[Mapping[str, Any]],
) -> list[dict[str, str | float | None]]:
    return [
        client.hit(
            entry["id"],
            entry["title"],
            entry["duration"],
            entry["channel"] or entry["uploader"],
        )
        for entry in entries
        if ids.VIDEO_ID.match(entry["id"] or "")
    ]
