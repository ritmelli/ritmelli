from ritmelli.features.playback.state import PlaybackState


def plays(deck: PlaybackState, /) -> bool:
    """Whether the deck plays, also while it is starved: it says loading then, as a
    track on its way does, but it is no longer starting."""
    return deck.status == "playing" or (deck.status == "loading" and not deck.starting)
