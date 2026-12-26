import time
from collections.abc import Mapping
from typing import Any

from ritmelli.kernel import Constant
from ritmelli.sources.youtube import attested, client, errors, failures, ids

AUDIO = "bestaudio[protocol^=http]/bestaudio/best"
ANY_AUDIO = "bestaudio/best"
ATTEMPTS = (AUDIO, AUDIO, ANY_AUDIO)
FAST_STREAM = {
    "player_client": ["visionos"],
    "player_skip": ["webpage", "configs", "initial_data", "js"],
    "skip": ["hls"],
}
TRIP = Constant(
    2,
    "failures",
    why="Fast failures in a row that stop the fast stream, so the home IP is not asked twice.",
)
PAUSE = Constant(
    1.0, "s", why="YouTube sometimes refuses a stream and gives it on the next try."
)

clock = time.time
sleep = time.sleep
breaker = 0


def fast_visitor() -> tuple[str, bool]:
    """The visitor that the fast stream sends, and whether Edge attested it. One read
    says both: between two, it can expire, or another process can drop it."""
    asked = attested.visitor()
    visitor = asked or client.music().headers.get("X-Goog-Visitor-Id")
    if not visitor:
        raise RuntimeError("no YouTube Music visitor id")
    return visitor, asked is not None


def stream_options(fast: bool, visitor: str | None = None) -> dict[str, Any]:
    chosen = client.options() | {
        "noplaylist": True,
        "skip_download": True,
        "format": AUDIO,
    }
    if fast:
        chosen["extractor_args"] = {
            "youtube": FAST_STREAM | {"visitor_data": [visitor or fast_visitor()[0]]}
        }
    return chosen


def _stream(target: str, chosen: Mapping[str, Any]) -> dict[str, str | float | None]:
    return _found(client.ydl(chosen).extract_info(target, download=False))


def _wait_until_it_opens(info: Mapping[str, Any]) -> None:
    now = clock()
    opens = info.get("available_at") or now
    if opens > now:
        sleep(opens - now)


def _found(info: Mapping[str, Any]) -> dict[str, str | float | None]:
    if info.get("entries"):
        info = info["entries"][0]
    if not info.get("url"):
        raise RuntimeError("YouTube didn't give an audio address")
    _wait_until_it_opens(info)
    video = info["id"]
    return {
        "stream": info["url"],
        "id": video,
        "duration": info.get("duration") or None,
        "title": info.get("title"),
        "channel": info.get("channel") or info.get("uploader"),
        "thumb": ids.thumb(video) if ids.VIDEO_ID.match(video) else None,
    }


def _attempt(target: str, audio: str) -> dict[str, str | float | None]:
    global breaker
    before = breaker
    fast = ""
    if breaker < TRIP:
        asked = attested.visitor()
        try:
            found = _stream(target, stream_options(True))
        except Exception as error:
            fast = str(error)
            if failures.kind(error) == "bot":
                breaker = int(TRIP)
                attested.forget(asked)
            else:
                breaker += 1
        else:
            breaker = 0
            return found
    try:
        return _stream(target, stream_options(False) | {"format": audio})
    except Exception as error:
        if errors.video_error(fast) and errors.video_error(str(error)):
            breaker = before
        raise


def resolve(text: str) -> dict[str, str | float | None]:
    target = ids.target(text)
    attested.refresh()
    failed: list[Exception] = []
    for audio in ATTEMPTS:
        if failed:
            sleep(PAUSE)
        try:
            return _attempt(target, audio)
        except Exception as error:
            if errors.video_error(str(error)):
                raise
            client.forget()
            failed.append(error)
    raise failed[-1]
