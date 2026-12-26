import time
from collections import Counter
from collections.abc import Mapping
from typing import Any, LiteralString, NamedTuple

from ritmelli import diagnostics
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


def fast_off() -> bool:
    return breaker >= TRIP or attested.refusal_stands()


def fast_visitor() -> tuple[str, bool]:
    """The visitor that the fast stream sends, and whether Edge attested it. One read
    says both: between two, it can expire, or be refused to another process."""
    asked = attested.visitor()
    visitor = asked or client.music().headers.get("X-Goog-Visitor-Id")
    if not visitor:
        raise RuntimeError("no YouTube Music visitor id")
    return visitor, asked is not None


def stream_options(fast: bool, visitor: str | None = None) -> dict[str, Any]:
    chosen = client.options() | {
        "noplaylist": True,
        "playlist_items": "1",
        "skip_download": True,
        "format": AUDIO,
    }
    if fast:
        chosen["extractor_args"] = {
            "youtube": FAST_STREAM | {"visitor_data": [visitor or fast_visitor()[0]]}
        }
    return chosen


def _stream(target: str, chosen: Mapping[str, Any]) -> dict[str, str | float | None]:
    info = client.ydl(chosen).extract_info(target, download=False)
    return _found(info, target)


def _wait_until_it_opens(info: Mapping[str, Any]) -> None:
    now = clock()
    opens = info.get("available_at") or now
    if opens > now:
        sleep(opens - now)


def _found(info: Mapping[str, Any], link: str) -> dict[str, str | float | None]:
    if info.get("entries"):
        info = info["entries"][0]
    if not info.get("url"):
        raise RuntimeError("YouTube didn't give an audio address")
    _wait_until_it_opens(info)
    video = ids.id_of(info["id"], info.get("extractor_key"), link)
    return {
        "stream": info["url"],
        "id": video,
        "duration": info.get("duration") or None,
        "title": info.get("title"),
        "channel": info.get("channel") or info.get("uploader"),
        "thumb": ids.thumb(video) if ids.VIDEO_ID.match(video) else None,
    }


class StreamPath(NamedTuple):
    fast: bool
    attested: bool


type Failure = tuple[StreamPath, Exception]
type Given = tuple[StreamPath, dict[str, str | float | None]]


def _ask(target: str, audio: str, fast: bool, failed: list[Failure]) -> Given | None:
    global breaker
    visitor, trusted = "", False
    try:
        if fast:
            visitor, trusted = fast_visitor()
        found = _stream(target, stream_options(fast, visitor) | {"format": audio})
    except Exception as error:
        failed.append((StreamPath(fast, trusted), error))
        failures.unexplained(error, "resolve")
        if fast and failures.kind(error) == "bot":
            attested.forget(visitor)
        elif fast:
            breaker += 1
        return None
    breaker = 0 if fast else breaker
    return StreamPath(fast, trusted), found


def _usual_error(failed: list[Failure]) -> Exception:
    return [error for path, error in failed if not path.fast][-1]


def _attempt(target: str, audio: str, off: bool, failed: list[Failure]) -> Given:
    """Asks one stream and then the other until one answers, the fast one last when it
    is off as the song starts. The breaker skips it, and so does its "not a bot" in
    this song, also when a new visitor came since."""
    global breaker
    before = breaker
    refused = any(path.fast and failures.kind(error) == "bot" for path, error in failed)
    for fast in (not off, off):
        if fast and (breaker >= TRIP or refused):
            continue
        if given := _ask(target, audio, fast, failed):
            return given
    if all(errors.video_error(str(error)) for _, error in failed[-2:]):
        breaker = before
    raise _usual_error(failed)


def _tell(failed: list[Failure], recovered: bool) -> None:
    counted: Counter[tuple[LiteralString, StreamPath]] = Counter(
        (failures.kind(error), path) for path, error in failed
    )
    for (kind, path), times in counted.items():
        diagnostics.reason(
            f"youtube.stream_{kind}",
            fast=path.fast,
            attested=path.attested,
            times=times,
            recovered=recovered,
            yt_dlp=failures.VERSION,
        )


def resolve(text: str) -> dict[str, str | float | None]:
    """Tells what failed on each path, and the path that gave the address: when YouTube
    refuses the audio later, to ffmpeg, only that record says how its address came."""
    target = ids.target(text)
    attested.refresh()
    off = fast_off()
    failed: list[Failure] = []
    for audio in ATTEMPTS:
        if failed:
            sleep(PAUSE)
        try:
            path, found = _attempt(target, audio, off, failed)
        except Exception as error:
            if errors.video_error(str(error)):
                break
            client.forget()
        else:
            _tell(failed, recovered=True)
            diagnostics.reason(
                "youtube.stream_given",
                fast=path.fast,
                attested=path.attested,
                tries=len(failed) + 1,
                fast_off=off,
                yt_dlp=failures.VERSION,
            )
            return found
    _tell(failed, recovered=False)
    raise _usual_error(failed)
