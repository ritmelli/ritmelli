from dataclasses import replace

from ritmelli.audio.effects import AdoptDeck, RepeatDeck
from ritmelli.features.library.state import DeckHeard
from ritmelli.features.playback.ops.plays import plays
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.kernel import Outcome, State


def handed(
    state: State, track: Track, frame: int, seconds: float, tag: str | None = None, /
) -> Outcome[NowPlaying]:
    before = replace(state[PlaybackState], backup=())
    anchor = Anchor(frame, seconds)
    deck = replace(before, track=track, error=None, repeat=False, anchor=anchor)
    playing = plays(before)
    if playing:
        deck = replace(deck, status="playing")
    unrepeat = (RepeatDeck(False),) if before.repeat else ()
    adopted = AdoptDeck(tag, lane="deck.load")
    heard = (DeckHeard(track.ref, seconds, True),) if playing else ()
    now = NowPlaying(track.ref, track.title)
    return Outcome(
        no_retries(state.put(deck)),
        effects=(*unrepeat, adopted),
        events=heard,
        result=now,
    )
