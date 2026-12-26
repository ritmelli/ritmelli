from dataclasses import dataclass

from ritmelli.audio.effects import ToneSent
from ritmelli.kernel import Outcome, Result, State, on


@dataclass(frozen=True)
class TonePlayed(Result):
    readers: int


@on(ToneSent)
def tone_sent(state: State, event: ToneSent, /) -> Outcome[TonePlayed]:
    return Outcome(state, result=TonePlayed(event.readers))
