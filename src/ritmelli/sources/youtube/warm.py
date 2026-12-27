from typing import Any, cast

from yt_dlp.networking import Request

from ritmelli.sources.youtube import address, client

ROBOTS = "https://www.youtube.com/robots.txt"


def warm() -> None:
    client.music()
    try:
        chosen = address.stream_options(not address.usual_first())
    except RuntimeError:
        chosen = address.stream_options(False)
    answer = client.ydl(chosen).urlopen(cast(Any, Request(ROBOTS, method="HEAD")))
    answer.read()
    answer.close()
