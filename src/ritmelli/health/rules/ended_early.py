from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.near_end import near_end
from ritmelli.features.queue.ops.retry import retry
from ritmelli.features.queue.state import QueueState
from ritmelli.health.ends import DeckEnd, DeckHandover
from ritmelli.health.origin_fields import origin_fields
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.health.wrong_on_deck import far_second


def _early(at: float, left: DeckEnd | DeckHandover, file_end: float, /) -> Wrong | None:
    """How a track left the deck in the look of `at`, when its audio was read only to
    its second `file_end` and it had more to play. It leaves in one look alone, so the
    time of the look tells two of them apart."""
    state, seconds = left.state, left.seconds
    track, queue = state[PlaybackState].track, state[QueueState]
    if track is None or not track.duration or near_end(file_end, track.duration):
        return None
    fields = {
        **origin_fields(track),
        **far_second(seconds, track.duration),
        "retries": queue.retries,
        "lost_most": seconds < track.duration / 2,
        "queued": len(queue.items),
    }
    return Wrong(at, fields)


def _dropped(now: Look, again: bool, /) -> Wrong | None:
    """A deck end that is early, when the queue loads its track again, or not, as
    `again` says."""
    end = now.end
    if not isinstance(end, DeckEnd) or (retry(*end) is not None) != again:
        return None
    return _early(now.at, end, end.seconds)


@rule("queue.stream_again", after=0.0)
def stream_again(now: Look, _before: Look, /) -> Wrong | None:
    return _dropped(now, True)


@rule("queue.ended_early", after=0.0, opens=1)
def ended_early(now: Look, _before: Look, /) -> Wrong | None:
    return _dropped(now, False)


@rule("transition.ended_early", after=0.0)
def handed_over_early(now: Look, _before: Look, /) -> Wrong | None:
    """A good transition starts before the end of the track too, by as much as its last
    notes and its silence ask. So what counts is the second the track was read to, and
    not the one it left at."""
    left = now.end
    if not isinstance(left, DeckHandover):
        return None
    return _early(now.at, left, left.file_end)
