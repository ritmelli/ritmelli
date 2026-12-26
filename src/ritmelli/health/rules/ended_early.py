from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.near_end import near_end
from ritmelli.features.queue.ops.retry import retry
from ritmelli.features.queue.state import QueueState
from ritmelli.health.origin_fields import origin_fields
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.health.wrong_on_deck import far_second


def _early(now: Look, again: bool, /) -> Wrong | None:
    """The end in this look, when its track had more to play and the queue loads it
    again, or not, as `again` says. An end is in one look alone, so the time of the look
    tells two of them apart."""
    if now.end is None:
        return None
    state, seconds = now.end
    track, queue = state[PlaybackState].track, state[QueueState]
    if track is None or not track.duration or near_end(seconds, track.duration):
        return None
    if (retry(state, seconds) is not None) != again:
        return None
    fields = {
        **origin_fields(track),
        **far_second(seconds, track.duration),
        "retries": queue.retries,
        "lost_most": seconds < track.duration / 2,
        "queued": len(queue.items),
    }
    return Wrong(now.at, fields)


@rule("queue.stream_again", after=0.0)
def stream_again(now: Look, _before: Look, /) -> Wrong | None:
    return _early(now, True)


@rule("queue.ended_early", after=0.0, opens=1)
def ended_early(now: Look, _before: Look, /) -> Wrong | None:
    return _early(now, False)
