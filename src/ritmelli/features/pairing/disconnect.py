"""Disconnect a paired phone: it leaves the list, and its open screen asks for a code
again. A phone that already left refuses.
As `server.py:2501-2505` of `v0.7.0`, `server.py:2439-2442` of `v0.7.0` and
`pareamento.py:141-148` of `v0.7.0`."""

from dataclasses import dataclass, replace

from ritmelli.features.pairing.state import PairingState
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.storage.effects import SavePhones


@command(roles={Role.PC}, example={"id": "a1b2c3d4"})
@dataclass(frozen=True)
class Disconnect(Command):
    """id is the id of the phone, as the pairing lists it."""

    id: str

    def apply(self, state: State, /) -> Outcome[Result]:
        pairing = state[PairingState]
        kept = tuple(phone for phone in pairing.phones if phone.id != self.id)
        if kept == pairing.phones:
            return Outcome(state, rejected=Rejected("pairing.already_disconnected"))
        online = tuple(each for each in pairing.online if each != self.id)
        return Outcome(
            state.put(replace(pairing, phones=kept, online=online)),
            effects=(SavePhones(kept),),
        )
