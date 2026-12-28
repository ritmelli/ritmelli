"""Previous: past 3 s of the record, or with an empty history, the record starts over.
Otherwise the last record of the history goes on the deck, and the one that leaves the
deck goes to the top of the queue, not to the history. While a record loads, past 3 s
from its start second or with an empty history it starts over at 0 s; otherwise it goes
back. An empty deck plays the last record, or with none refuses. With track=True,
previous always goes back one track or refuses if the history is empty. Once the app is
closing, previous refuses. See
`server.py:1198-1218` of `v0.7.0` and `server.py:2152-2157` of `v0.7.0`.
"""

from dataclasses import dataclass, replace

from ritmelli.audio.effects import ReadPosition, SeekDeck
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_position_read import RESTART
from ritmelli.features.queue.ops.went_back import WentBack, went_back
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.cancel_preparation import cancel_preparation
from ritmelli.kernel import Command, Outcome, Rejected, Role, State, command


@command(roles={Role.PC, Role.PHONE, Role.REMOTE}, example={})
@dataclass(frozen=True)
class Previous(Command):
    track: bool = False

    def apply(self, state: State, /) -> Outcome[WentBack]:
        history = state[QueueState].history
        deck = state[PlaybackState]
        if not history and (self.track or deck.track is None):
            return Outcome(state, rejected=Rejected("queue.no_previous"))
        match deck:
            case PlaybackState(track=Track(ref=ref), starting=False) if history:
                tag = f"track:{ref}" if self.track else ref
                return Outcome(state, reply_on=ReadPosition(tag))
            case PlaybackState(starting=True, anchor=Anchor(seconds=start)) if (
                not self.track and (not history or start > RESTART)
            ):
                seek = (SeekDeck(0.0),) if deck.load_sent else ()
                state = state.put(replace(deck, anchor=Anchor(0, 0.0)))
                return Outcome(
                    *cancel_preparation(state, *seek), result=WentBack("start")
                )
            case _:
                return went_back(state, False)
