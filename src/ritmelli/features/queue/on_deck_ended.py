from ritmelli.audio.effects import DeckEnded, LoadDeck
from ritmelli.features.playback.ops.ended import ended
from ritmelli.features.playback.ops.rewound import rewound
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.near_end import near_end
from ritmelli.features.queue.ops.retry import retry
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, Result, State, on


@on(DeckEnded)
def deck_ended(state: State, event: DeckEnded, /) -> Outcome[Result]:
    load, track = event.of, state[PlaybackState].track
    file = isinstance(load, LoadDeck) and not load.streaming
    saved = track is not None and track.ref.startswith("shelf:")
    if not (file and saved) and (retried := retry(state, event.seconds)):
        return retried
    over = ended(state, event.frame, event.seconds)
    match state[PlaybackState]:
        case PlaybackState(track=Track(duration=duration), repeat=True) if (
            event.seconds and near_end(event.seconds, duration)
        ):
            return rewound(over)
        case _:
            changed = (DeckChanged(moved=True),)
            return went_on(state) or Outcome(over, events=changed)
