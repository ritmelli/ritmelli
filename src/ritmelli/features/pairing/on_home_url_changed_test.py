from ritmelli.features.pairing.on_home_url_changed import home_url_changed
from ritmelli.features.pairing.state import HomeUrlChanged, PairingState
from ritmelli.kernel import Outcome, State


def test_the_home_address_and_pc_name_take_the_new_ones_and_the_code_stays() -> None:
    url = "http://192.0.2.1:8799/t/ritmelli/"
    showing = State().put(PairingState(code="123456"))
    assert home_url_changed(showing, HomeUrlChanged(url, "RITMELLI-PC")) == Outcome(
        State().put(PairingState(code="123456", home_url=url, pc_name="RITMELLI-PC"))
    )
