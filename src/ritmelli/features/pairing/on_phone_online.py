from dataclasses import replace

from ritmelli.features.pairing.state import PairingState, PhoneOnline
from ritmelli.kernel import Outcome, Result, State, on


@on(PhoneOnline)
def phone_online(state: State, event: PhoneOnline, /) -> Outcome[Result]:
    pairing = state[PairingState]
    others = tuple(each for each in pairing.online if each != event.id)
    paired = any(phone.id == event.id for phone in pairing.phones)
    online = (*others, event.id) if event.on and paired else others
    return Outcome(state.put(replace(pairing, online=online)))
