import contextlib
import importlib
import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from ritmelli.sources.child import Answer
from ritmelli.sources.youtube import errors, ids

WARMED = ("album", "download", "search", "similar", "songs")

Progress = Callable[[float], None]


def _resolve(request: Mapping[str, Any], _: Progress) -> object:
    url = ids.target(request["target"])
    from ritmelli.sources.youtube import address

    return address.resolve(url)


def _channel(request: Mapping[str, Any], _: Progress) -> object:
    from ritmelli.sources.youtube import client

    return client.channel_of(request["target"])


def _search(request: Mapping[str, Any], _: Progress) -> object:
    from ritmelli.sources.youtube import search

    return search.search(request["text"], request["count"], request["start"])


def _songs(request: Mapping[str, Any], _: Progress) -> object:
    from ritmelli.sources.youtube import songs

    return songs.find(request["text"], request["count"])


def _similar(request: Mapping[str, Any], _: Progress) -> object:
    seed = ids.video_id(request["target"])
    from ritmelli.sources.youtube import similar

    return similar.find(seed, request["count"], request["shortest"], request["longest"])


def _album_track(request: Mapping[str, Any], _: Progress) -> object:
    from ritmelli.sources.youtube import album

    return album.find(request["hit"], request["kind"])


def _download(request: Mapping[str, Any], progress: Progress) -> object:
    url = ids.target(request["target"])
    from ritmelli.sources.youtube import download

    return download.download(
        url,
        Path(request["folder"]),
        progress,
        temporary=request.get("temporary") is True,
    )


def _warm(_: Mapping[str, Any], __: Progress) -> None:
    try:
        for name in WARMED:
            importlib.import_module(f"ritmelli.sources.youtube.{name}")
        from ritmelli.sources.youtube import warm

        warm.warm()
    except Exception as error:
        print(f"warm failed ({errors.message(error)})", file=sys.stderr)
        with contextlib.suppress(Exception):
            from ritmelli.sources.youtube import failures

            failures.record(error, "warm")


ANSWERS: dict[str, Answer] = {
    "resolve": _resolve,
    "channel": _channel,
    "search": _search,
    "songs": _songs,
    "similar": _similar,
    "album_track": _album_track,
    "download": _download,
    "warm": _warm,
}

if os.environ.get("PROOF_SOURCE"):
    from ritmelli.sources.youtube import sleeper

    ANSWERS = sleeper.ANSWERS


def said(error: Exception) -> tuple[str, bool]:
    keep = errors.video_error(str(error)) or type(error) is ValueError
    return errors.message(error), keep
