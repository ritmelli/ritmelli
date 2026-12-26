from dataclasses import replace

from ritmelli.audio.effects import PauseDeck, SilenceQuickSounds, StopDeck
from ritmelli.features.playback.ops.plays import plays
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Effect, State


def paused(state: State, /) -> tuple[State, tuple[Effect, ...]]:
    quiet = SilenceQuickSounds(lane="queue.again")
    deck = replace(state[PlaybackState], on_top=())
    if deck.status not in ("playing", "loading"):
        return state.put(deck), (quiet,)
    stop = PauseDeck() if plays(deck) or deck.load_sent else StopDeck()
    deck = replace(deck, status="paused")
    return state.put(deck), (stop, quiet)
