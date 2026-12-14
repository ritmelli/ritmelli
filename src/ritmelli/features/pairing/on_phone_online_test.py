from ritmelli.features.pairing.on_phone_online import phone_online
from ritmelli.features.pairing.state import PairingState, Phone, PhoneOnline
from ritmelli.kernel import Outcome, State

AT = "2026-01-01T00:00:00+00:00"
ONE = Phone("a1b2c3d4", "Android · Chrome", AT, AT, "a1b2c3d4e5")
TWO = Phone("f6e5d4c3", "iPhone · Safari", AT, AT, "f6e5d4c3b2")


def test_a_paired_phone_comes_online_after_the_others_and_leaves_alone() -> None:
    def at(*online: str) -> State:
        return State().put(PairingState(phones=(ONE, TWO), online=online))

    sent = [(ONE.id, True), (TWO.id, True), (ONE.id, False), (TWO.id, False)]
    heard = [phone_online(at(TWO.id), PhoneOnline(*each)) for each in sent]
    assert heard == [
        Outcome(at(TWO.id, ONE.id)),
        Outcome(at(TWO.id)),
        Outcome(at(TWO.id)),
        Outcome(at()),
    ]


def test_a_phone_that_is_not_paired_does_not_come_online() -> None:
    paired = State().put(PairingState(phones=(ONE,)))
    assert phone_online(paired, PhoneOnline(TWO.id, True)) == Outcome(paired)
