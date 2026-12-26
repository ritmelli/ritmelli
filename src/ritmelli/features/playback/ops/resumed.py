from dataclasses import replace

from ritmelli.audio.effects import ResumeDeck, SeekDeck
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.back import back
from ritmelli.features.queue.state import DeckAsked, QueueState, StreamAsked
from ritmelli.kernel import Outcome, Rejected, Result, State


def resumed(state: State, /) -> Outcome[Result]:
    deck = state[PlaybackState]
    if deck.status == "idle":
        last = back(state)
        if last is None:
            return Outcome(state, rejected=Rejected("playback.nothing_to_resume"))
        state, track = last
        return Outcome(state, events=(DeckAsked(track, 0.0, False),))
    if deck.status == "ended":
        playing = state.put(replace(deck, status="playing"))
        return Outcome(playing, effects=(SeekDeck(0.0),))
    if deck.status != "paused":
        return Outcome(state)
    if deck.starting:
        loading = state.put(replace(deck, status="loading"))
        if deck.load_sent:
            return Outcome(loading, effects=(ResumeDeck(),))
        waits = state[QueueState].waiting is not None
        return Outcome(loading, events=(StreamAsked(),) if waits else ())
    playing = state.put(replace(deck, status="playing"))
    return Outcome(playing, effects=(ResumeDeck(),))
