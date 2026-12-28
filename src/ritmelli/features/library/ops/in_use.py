from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def _on_next_deck(state: State, ref: str, /) -> bool:
    transition = state[TransitionState]
    qid = transition.qid if prepared(state) else None
    queued = (each.ref for each in state[QueueState].items if each.qid == qid)
    armed = (transition.armed.entry.ref,) if transition.armed else ()
    return ref in (*queued, *armed)


def in_use(state: State, ref: str, /) -> bool:
    deck = state[PlaybackState]
    loaded = deck.load_sent or not deck.starting
    on_deck = loaded and deck.track is not None and deck.track.ref == ref
    on_top = any(sound.ref == ref for sound in deck.on_top)
    return on_deck or on_top or _on_next_deck(state, ref)
