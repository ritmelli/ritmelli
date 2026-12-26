import sys
from collections.abc import Iterable
from typing import Any

from ritmelli.sources.youtube import client, errors, failures, ids

KINDS = {
    "MUSIC_VIDEO_TYPE_ATV": "song",
    "MUSIC_VIDEO_TYPE_OMV": "video",
    "MUSIC_VIDEO_TYPE_UGC": "upload",
}

Track = tuple[str, str, float | None, str | None, str | None]


def find(
    target: str, count: int, shortest: float, longest: float
) -> list[dict[str, Any]]:
    seed = ids.video_id(target)
    failed: Exception | None = None
    try:
        found = _fitting(_radio(seed, count), seed, shortest, longest)
        reason = "gave no track that fits"
    except Exception as error:
        found, reason, failed = [], f"failed ({errors.message(error)})", error
    if not found:
        print(
            f"similar: the YouTube Music radio of {seed} {reason}; using the YouTube Mix",
            file=sys.stderr,
        )
        try:
            found = _fitting(_mix(seed, count), seed, shortest, longest)
        finally:
            if failed is not None:
                failures.record(failed, "similar", recovered=bool(found))
    return found[:count]


def _radio(seed: str, count: int) -> list[Track]:
    playlist: Any = client.music().get_watch_playlist(
        videoId=seed, radio=True, limit=count
    )
    return [
        (
            track["videoId"],
            track["title"],
            client.seconds(track["length"]),
            client.artists(track),
            KINDS.get(track["videoType"]),
        )
        for track in playlist["tracks"]
    ]


def _mix(seed: str, count: int) -> list[Track]:
    chosen = client.options() | {"extract_flat": "in_playlist", "playlistend": count}
    url = f"https://www.youtube.com/watch?v={seed}&list=RD{seed}"
    info = client.trimmed(client.ydl(chosen).extract_info(url, download=False))
    return [
        (entry["id"], entry["title"], entry["duration"], entry["channel"], None)
        for entry in info.get("entries", [])
    ]


def _fitting(
    tracks: Iterable[Track], seed: str, shortest: float, longest: float
) -> list[dict[str, Any]]:
    return [
        {"hit": client.hit(video, title, duration, channel), "kind": kind}
        for video, title, duration, channel, kind in tracks
        if video != seed and duration and shortest <= duration <= longest
    ]
