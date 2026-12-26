import re

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.sources.offline import offline
from ritmelli.sources.video_error import video_error

FFMPEG_EXIT = re.compile(r"ffmpeg did not exit with code 0: (-?\d+)?")
SERVER_REFUSED = 8


def _audio_lost(said: str, /) -> bool:
    """The address came and the audio did not. ffmpeg leaves only its exit code, whose
    last byte is 8 when a server answered and refused. With any other, or with none, the
    connection may be what failed. Windows gives the code in 32 bits with no sign."""
    ended = FFMPEG_EXIT.search(said)
    if ended is None:
        return False
    return ended[1] is None or int(ended[1]) % 256 != SERVER_REFUSED


def _failed(now: Look, before: Look, /) -> Wrong | None:
    """A track that failed since the look before and left the deck empty. Its error
    stays there until something plays, so only the first look with it counts. An error
    of a device goes to the deck too, and is not one of the queue. By then the deck has
    no track, and the look before may never have had it: the title in the error is what
    tells one song from another."""
    deck = now.state[PlaybackState]
    error = deck.error
    if deck.status != "idle" or error is None or not error.key.startswith("queue."):
        return None
    if error is before.state[PlaybackState].error:
        return None
    detail = error.params.get("detail")
    said = detail if isinstance(detail, str) else ""
    no_internet = offline(said)
    queued = len(now.state[QueueState].items)
    fields = {"queued": queued, "offline": no_internet}
    counts = not (no_internet or _audio_lost(said))
    song = error.params.get("title") if video_error(said) else None
    return Wrong(now.at, fields, counts, once=song)


@rule("playback.gave_up", after=0.0, opens=3)
def gave_up(now: Look, before: Look, /) -> Wrong | None:
    return None if now.state[QueueState].items else _failed(now, before)


@rule("queue.stopped", after=0.0, opens=3)
def queue_stopped(now: Look, before: Look, /) -> Wrong | None:
    return _failed(now, before) if now.state[QueueState].items else None
