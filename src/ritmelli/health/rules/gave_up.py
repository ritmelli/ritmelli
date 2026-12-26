import re

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.video_id import video_id
from ritmelli.features.queue.state import QueueState
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.sources.offline import offline
from ritmelli.sources.rate_limit import RATE_LIMIT

FFMPEG_EXIT = re.compile(r"ffmpeg did not exit with code 0: (\d+)?")
SERVER_REFUSED = 8
NO_AUDIO = "the decoder gave no audio"
VIDEO_ID = re.compile(r"[\w-]{11}(?=: )")


def _audio_lost(said: str, /) -> bool:
    """The address came, the audio did not, and the connection may be what failed. A
    failed ffmpeg leaves only its exit code, whose last byte is 8 when a server answered
    and refused. Windows gives the code in 32 bits with no sign. A connection lost after
    the header of the song ends ffmpeg with 0 and no sound, and the feeder says so."""
    ended = FFMPEG_EXIT.search(said)
    if ended is None:
        return said == NO_AUDIO
    return ended[1] is None or int(ended[1]) % 256 != SERVER_REFUSED


def _counted_once(said: str, title: object, /) -> object:
    """The song that failed. Asked for again it says nothing new, whatever its failure,
    so it counts once. The id of its video is the same by any link: the text begins with
    it, or the title is still the link. YouTube holding this PC back is of no song, and
    counts each time. Its words come after the id, which can have 429 in it."""
    video = VIDEO_ID.match(said)
    if RATE_LIMIT.search(said, video.end() if video else 0):
        return None
    return video[0] if video else video_id(str(title)) or title


def _failed(now: Look, before: Look, /) -> Wrong | None:
    """A track that failed since the look before, or before any look, and left the deck
    empty. Its error stays there until something plays, so only the first look with it
    counts. An error of a device goes to the deck too, and is not one of the queue. By
    then the deck has no track, and the look before may never have had it: only the
    error tells one song from another."""
    deck = now.state[PlaybackState]
    error = deck.error
    if deck.status != "idle" or error is None or not error.key.startswith("queue."):
        return None
    if before is not now and error is before.state[PlaybackState].error:
        return None
    detail = error.params.get("detail")
    said = detail if isinstance(detail, str) else ""
    no_internet = offline(said)
    queued = len(now.state[QueueState].items)
    fields = {"queued": queued, "offline": no_internet}
    counts = not (no_internet or _audio_lost(said))
    song = _counted_once(said, error.params.get("title"))
    return Wrong(now.at, fields, counts, once=song)


@rule("playback.gave_up", after=0.0, opens=3)
def gave_up(now: Look, before: Look, /) -> Wrong | None:
    return None if now.state[QueueState].items else _failed(now, before)


@rule("queue.stopped", after=0.0, opens=3)
def queue_stopped(now: Look, before: Look, /) -> Wrong | None:
    return _failed(now, before) if now.state[QueueState].items else None
