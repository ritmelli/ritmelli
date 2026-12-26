import json
import sys
from collections.abc import Mapping
from functools import reduce
from pathlib import Path
from typing import Any

from yt_dlp import YoutubeDL
from ytmusicapi import YTMusic

from ritmelli.sources.youtube import failures, ids

FIELDS = ("id", "title", "duration", "channel", "uploader")
SECTIONS = ("searchSuggestionsSectionRenderer", "musicShelfRenderer")


class Music(YTMusic):
    def suggestions(
        self, text: str
    ) -> tuple[list[tuple[str, str]], list[dict[str, str | float | None]]]:
        answer = self._send_request("music/get_search_suggestions", {"input": text})
        rows = [
            item["musicResponsiveListItemRenderer"]
            for section in _sections(answer)
            for item in section.get("contents", [])
            if "musicResponsiveListItemRenderer" in item
        ]
        names: dict[str, str] = {}
        songs: list[dict[str, str | float | None]] = []
        for row in rows:
            columns = [_runs(column) for column in row.get("flexColumns", [])]
            texts = ["".join(run["text"] for run in runs) for runs in columns]
            linked = [
                *((title, row) for title in texts[:1] if title),
                *((run["text"], run) for runs in columns for run in runs),
            ]
            for name, link in linked:
                match link:
                    case {
                        "navigationEndpoint": {
                            "browseEndpoint": {
                                "browseId": channel,
                                "browseEndpointContextSupportedConfigs": {
                                    "browseEndpointContextMusicConfig": {
                                        "pageType": "MUSIC_PAGE_TYPE_ARTIST"
                                    }
                                },
                            }
                        }
                    }:
                        names.setdefault(channel, name)
                    case _:
                        pass
            match [text.split(" • ") for text in texts]:
                case [_, ["Song", channel, *_], *_] if video := _video(row):
                    songs.append(hit(video, texts[0], None, channel))
                case _:
                    pass
        return [(name, channel) for channel, name in names.items()], songs


def _sections(answer: Mapping[str, Any]) -> list[dict[str, Any]]:
    given = [
        section
        for outer in answer.get("contents", [])
        for section in outer.get("sectionListRenderer", {}).get("contents", [outer])
    ]
    known = [section[kind] for section in given for kind in SECTIONS if kind in section]
    if answer.get("contents") and not known:
        kinds = ", ".join(kind for section in given for kind in section)
        raise KeyError(f"no known section: {kinds}")
    return known


def _runs(column: Mapping[str, Any]) -> list[dict[str, Any]]:
    shown = column.get("musicResponsiveListItemFlexColumnRenderer", {})
    runs = shown.get("text", {}).get("runs", [])
    return [run for run in runs if run.get("text")]


def _video(row: Mapping[str, Any]) -> str | None:
    watch = row.get("navigationEndpoint", {}).get("watchEndpoint", {})
    return row.get("playlistItemData", {}).get("videoId") or watch.get("videoId")


kept_ydls: dict[str, YoutubeDL] = {}
kept_music: Music | None = None


def seconds(text: object) -> int | None:
    try:
        parts = [int(part) for part in str(text).split(":")]
    except ValueError:
        return None
    return reduce(lambda total, part: total * 60 + part, parts)


def artists(item: Mapping[str, Any]) -> str | None:
    names = [each["name"] for each in item.get("artists") or () if each.get("name")]
    return ", ".join(names) or None


def hit(
    video: str, title: str, duration: float | None, channel: str | None
) -> dict[str, str | float | None]:
    return {
        "ref": f"youtube:{video}",
        "title": title,
        "duration": duration,
        "channel": channel,
        "thumb": ids.thumb(video),
    }


def _shipped(name: str) -> str | None:
    app = Path(sys.executable).parent
    places = (app / "_internal" / "bin" / name, app / "bin" / name)
    return next((str(place) for place in places if place.is_file()), None)


def options() -> dict[str, Any]:
    deno = {"path": path} if (path := _shipped("deno.exe")) else {}
    chosen: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "logtostderr": True,
        "js_runtimes": {"deno": deno, "node": {}},
    }
    if ffmpeg := _shipped("ffmpeg.exe"):
        chosen["ffmpeg_location"] = ffmpeg
    return chosen


def ydl(chosen: Mapping[str, Any]) -> YoutubeDL:
    key = json.dumps(chosen, sort_keys=True)
    if key not in kept_ydls:
        kept_ydls[key] = YoutubeDL(json.loads(key))
    return kept_ydls[key]


def trimmed(info: Mapping[str, Any]) -> dict[str, Any]:
    kept = {field: info.get(field) for field in FIELDS}
    if info.get("entries") is not None:
        kept["entries"] = [trimmed(entry) for entry in info["entries"]]
    return kept


def music() -> Music:
    global kept_music
    if kept_music is None:
        made = Music()
        if not made.headers.get("X-Goog-Visitor-Id"):
            return made
        kept_music = made
    return kept_music


def channel_of(video: str) -> str | None:
    try:
        song = music().get_song(video)
    except Exception as error:
        failures.record(error, "channel")
        return None
    details: dict[str, Any] = song.get("videoDetails") or {}
    return details.get("author")


def forget() -> None:
    global kept_music
    kept_ydls.clear()
    kept_music = None
