from dataclasses import replace

from ritmelli.audio.effects import DeckFailed
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.stream_failed import saving, stream_failed
from ritmelli.features.queue.ops.video_id import VIDEO
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve


@on(DeckFailed)
def deck_failed(state: State, event: DeckFailed, /) -> Outcome[Result]:
    deck = state[PlaybackState]
    track = deck.track
    if track is not None and track.ref.startswith("youtube:"):
        video = event.of.stream_duration and VIDEO.fullmatch(track.ref[8:])
        free = not (deck.backup or saving(state, track.ref))
        available = event.of.streaming if track.similar else video and free
        if available:
            ref, reason = track.ref, event.reason
            backup = Resolve(
                ref, similar=track.similar, stream_error=reason, lane="deck.load"
            )
            waiting = replace(deck, load_sent=False, backup=(backup,))
            return Outcome(state.put(waiting), reply_on=backup)
    return stream_failed(state, event.reason, None)
