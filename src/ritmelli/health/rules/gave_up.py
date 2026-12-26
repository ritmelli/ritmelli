from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.sources.offline import offline


def _failed(now: Look, before: Look, /) -> Wrong | None:
    """A track that failed since the look before, or before any look, and left the deck
    empty. Its error stays there until something plays, so only the first look with it
    counts. An error of a device goes to the deck too, and is not one of the queue."""
    deck = now.state[PlaybackState]
    error = deck.error
    if deck.status != "idle" or error is None or not error.key.startswith("queue."):
        return None
    if before is not now and error is before.state[PlaybackState].error:
        return None
    detail = error.params.get("detail")
    no_internet = isinstance(detail, str) and offline(detail)
    queued = len(now.state[QueueState].items)
    return Wrong(now.at, {"queued": queued, "offline": no_internet})


@rule("playback.gave_up", after=0.0)
def gave_up(now: Look, before: Look, /) -> Wrong | None:
    return None if now.state[QueueState].items else _failed(now, before)


@rule("queue.stopped", after=0.0)
def queue_stopped(now: Look, before: Look, /) -> Wrong | None:
    return _failed(now, before) if now.state[QueueState].items else None
