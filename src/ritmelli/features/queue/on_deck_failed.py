from dataclasses import replace

from ritmelli.audio.effects import DeckFailed
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve
from ritmelli.sources.offline import offline


@on(DeckFailed)
def deck_failed(state: State, event: DeckFailed, /) -> Outcome[Result]:
    deck = state[PlaybackState]
    track = deck.track
    if track is not None and track.similar and track.ref.startswith("youtube:"):
        if event.of.streaming:
            backup = Resolve(
                track.ref, similar=True, stream_error=event.reason, lane="deck.load"
            )
            return Outcome(state.put(replace(deck, load_sent=False)), reply_on=backup)
    over = _started_over(state, event.reason)
    return over or stream_failed(state, event.reason, None)


def _started_over(state: State, reason: str, /) -> Outcome[Result] | None:
    deck, queue = state[PlaybackState], state[QueueState]
    retried = queue.retrying and not offline(reason)
    match deck:
        case PlaybackState(
            Track() as track, repeat=True, anchor=Anchor(seconds=at)
        ) if retried and at:
            loaded, resolve = load(state, track, 0.0, True)
        case _:
            return None
    over = replace(loaded[PlaybackState], status=deck.status, error=deck.error)
    kept = replace(loaded[QueueState], retrying=queue.retrying, retries=queue.retries)
    changed = (DeckChanged(moved=True),)
    return Outcome(loaded.put(over).put(kept), effects=(resolve,), events=changed)
