from dataclasses import replace

from ritmelli.features.playback.ops.rewound import rewound
from ritmelli.features.playback.state import Anchor, PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State


def started_over(state: State, /) -> Outcome[Result] | None:
    deck = state[PlaybackState]
    past_0 = deck.anchor is not None and deck.anchor.seconds
    if not (deck.repeat and past_0 and state[QueueState].retrying):
        return None
    return rewound(state.put(replace(deck, anchor=Anchor(0, 0.0))))
