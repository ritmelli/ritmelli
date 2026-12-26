import sys
from collections.abc import Iterable, Mapping
from typing import Any

from ritmelli.kernel import Constant
from ritmelli.sources.youtube import client, errors, failures, words

SUGGESTED_UP_TO = Constant(
    3,
    "results",
    why="A request for a few songs wants the one it names, which the suggestion"
    " gives first. A longer list wants the artist page or the search.",
)
PLAYABLE = ("song", "video")


def find(text: str, count: int) -> list[dict[str, str | float | None]]:
    artists, suggested = _suggestions(text)
    named = [song for song in suggested if _named(text, song)]
    if named and count <= int(SUGGESTED_UP_TO):
        return _found("the suggestion", [named[0]])
    if songs := _most_played(text, artists):
        return _found("the suggested artist", songs[:count])
    found = client.music().search(text)
    if found and found[0]["resultType"] == "artist":
        top = found[0]["artists"][0]
        if songs := _most_played(text, [(top["name"], top["id"])]):
            return _found("the artist at the top", songs[:count])
    playable = (item for item in found if item["resultType"] in PLAYABLE)
    return _found("the search", _hits(playable, None)[:count])


def _suggestions(
    text: str,
) -> tuple[list[tuple[str, str]], list[dict[str, str | float | None]]]:
    try:
        return client.music().suggestions(text)
    except Exception as error:
        print(
            f"songs: no suggestion ({errors.message(error)}), so the search alone",
            file=sys.stderr,
        )
        failures.record(error, "songs")
        return [], []


def _named(text: str, song: Mapping[str, Any]) -> bool:
    title = str(song["title"])
    named = f"{title} {song['channel']}"
    return words.only_artist(text, named) and not words.extra_version(text, title)


def _most_played(
    text: str, artists: Iterable[tuple[str, str]]
) -> list[dict[str, str | float | None]]:
    chosen = next(
        (channel for name, channel in artists if words.only_artist(text, name)), None
    )
    if chosen is None:
        return []
    page = client.music().get_artist(chosen)
    if not words.only_artist(text, page["name"]):
        return []
    return _hits(page["songs"].get("results", ()), page["name"])


def _hits(
    items: Iterable[Mapping[str, Any]], artist: str | None
) -> list[dict[str, str | float | None]]:
    return [
        client.hit(
            item["videoId"],
            item["title"],
            item.get("duration_seconds"),
            client.artists(item) or artist,
        )
        for item in items
        if item["videoId"]
    ]


def _found(
    way: str, songs: list[dict[str, str | float | None]]
) -> list[dict[str, str | float | None]]:
    titles = " | ".join(str(song["title"]) for song in songs)
    print(f"songs: by {way}: {titles}", file=sys.stderr)
    return songs
