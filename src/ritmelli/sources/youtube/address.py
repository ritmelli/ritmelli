import contextlib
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


def fast_visitor(music_first: bool = False) -> tuple[str, bool]:
    """The visitor that the fast stream sends, and whether Edge attested it. One read
    says both: between two, it can expire, or another process can drop it."""
    if music_first:
        with contextlib.suppress(Exception):
            client.music()
    asked = None if music_first and client.kept_music else attested.visitor()
    visitor = asked or client.music().headers.get("X-Goog-Visitor-Id")
    if not visitor:
        raise RuntimeError("no YouTube Music visitor id")
    return visitor, asked is not None


def refuse(visitor: str | None, trusted: bool) -> None:
    """Drops a visitor of YouTube Music. One of Edge is left out by its refusal."""
    global breaker
    if not trusted:
        client.forget_music()
    if not attested.refuse(visitor, trusted):
        breaker = int(TRIP)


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

USUAL = StreamPath(fast=False, attested=False)


def _asks_fast(last: bool, failed: list[Failure]) -> bool:
    """With `last`, refused before the song: asked once, when the usual stream fails."""
    if last:
        return len(failed) == 1
    return not any(path.fast and failures.kind(why) == "bot" for path, why in failed)


def _attempt(
    target: str, audio: str, last: bool, failed: list[Failure], gone: Exception | None
) -> tuple[StreamPath, dict[str, str | float | None]]:
    """`gone` is the video error of the usual stream, which is not asked again."""
    global breaker
    before = breaker
    fast = ""
    if breaker < TRIP and _asks_fast(last, failed):
        visitor, trusted = None, False
        try:
            visitor, trusted = fast_visitor(music_first=last)
            found = _stream(target, stream_options(True, visitor))
        except Exception as error:
            failed.append((StreamPath(fast=True, attested=trusted), error))
            failures.unexplained(error, "resolve")
            fast = str(error)
            if failures.kind(error) == "bot":
                refuse(visitor, trusted)
            else:
                breaker += 1
            if last and gone is None:
                client.forget_music()
        else:
            breaker = 0
            return StreamPath(fast=True, attested=trusted), found
    try:
        if gone is not None:
            raise gone
        return USUAL, _stream(target, stream_options(False) | {"format": audio})
    except Exception as error:
        if errors.video_error(fast) and errors.video_error(str(error)):
            breaker = before
        raise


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
    fast_off = breaker >= TRIP
    last = not fast_off and attested.refused()
    failed: list[Failure] = []
    gone: Exception | None = None
    for audio in ATTEMPTS:
        if failed:
            sleep(PAUSE)
        try:
            path, found = _attempt(target, audio, last, failed, gone)
        except Exception as error:
            if gone is not None:
                break
            failed.append((USUAL, error))
            failures.unexplained(error, "resolve")
            if errors.video_error(str(error)):
                if not (last and _asks_fast(last, failed)):
                    break
                gone = error
            client.kept_ydls.clear()
            if not last:
                client.forget_music()
        else:
            _tell(failed, recovered=True)
            diagnostics.reason(
                "youtube.stream_given",
                fast=path.fast,
                attested=path.attested,
                tries=len(failed) + 1,
                fast_off=fast_off,
                yt_dlp=failures.VERSION,
            )
            return found
    _tell(failed, recovered=False)
    raise gone or failed[-1][1]
