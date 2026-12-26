from dataclasses import replace

from ritmelli.audio.effects import DeckStarted
from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.playback.ops.started import NowPlaying, started
from ritmelli.features.queue.ops.no_retries import ends_internet_wait
from ritmelli.kernel import Outcome, State, on


@on(DeckStarted)
def deck_started(state: State, event: DeckStarted, /) -> Outcome[NowPlaying]:
    state = ends_internet_wait(state)
    done = started(state, event.frame, event.seconds)
    track = None if done.result is None else done.result.ref
    asked = SimilarAsked(new_track=True, track=track, video=event.of.tag)
    return replace(done, events=(*done.events, asked))
