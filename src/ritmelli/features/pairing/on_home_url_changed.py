from dataclasses import replace

from ritmelli.features.pairing.state import HomeUrlChanged, PairingState
from ritmelli.kernel import Outcome, Result, State, on


@on(HomeUrlChanged)
def home_url_changed(state: State, event: HomeUrlChanged, /) -> Outcome[Result]:
    return Outcome(
        state.put(replace(state[PairingState], home_url=event.url, pc_name=event.name))
    )
