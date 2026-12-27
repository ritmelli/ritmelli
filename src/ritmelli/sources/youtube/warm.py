from typing import Any, cast

from yt_dlp.networking import Request

from ritmelli.sources.youtube import address, attested, client

ROBOTS = "https://www.youtube.com/robots.txt"


def warm() -> None:
    client.music()
    try:
        fast = address.breaker < address.TRIP and not attested.refusal_stands()
        chosen = address.stream_options(fast)
    except RuntimeError:
        chosen = address.stream_options(False)
    answer = client.ydl(chosen).urlopen(cast(Any, Request(ROBOTS, method="HEAD")))
    answer.read()
    answer.close()
