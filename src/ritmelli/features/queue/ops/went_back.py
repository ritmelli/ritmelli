from dataclasses import dataclass

from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.ops.rewound import rewound
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.advance import CLOSING
from ritmelli.features.queue.ops.back import back
from ritmelli.features.queue.ops.deleted import deleted
from ritmelli.features.queue.ops.entry_of import entry_of
from ritmelli.features.queue.ops.numbered import numbered
from ritmelli.features.queue.ops.place import place
from ritmelli.features.transition.ops.cancel_preparation import cancel_preparation
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Result, State


@dataclass(frozen=True)
class WentBack(Result):
    did: str


def went_back(state: State, restart: bool, /) -> Outcome[WentBack]:
    if state[WindowState].closing:
        return Outcome(state, rejected=CLOSING)
    last = None if restart else back(state)
    if last is None:
        state, seek = rewound(state)
        return Outcome(*cancel_preparation(state, seek), result=WentBack("start"))
    state, track = last
    leaving = state[PlaybackState].track
    if leaving is not None and not deleted(state, leaving.ref):
        state, entry = numbered(state, entry_of(leaving))
        state, _ = place(state, entry, True)
    state, resolve = load(state, track, 0.0, False)
    return Outcome(
        *cancel_preparation(state, resolve),
        events=(DeckChanged(moved=True),),
        result=WentBack("previous"),
    )
