from ritmelli.features.pairing.on_phone_online import phone_online
from ritmelli.features.pairing.state import PairingState, Phone, PhoneOnline
from ritmelli.kernel import Outcome, State

AT = "2026-01-01T00:00:00+00:00"
ONE = Phone("a1b2c3d4", "Android · Chrome", AT, AT, "a1b2c3d4e5")
TWO = Phone("f6e5d4c3", "iPhone · Safari", AT, AT, "f6e5d4c3b2")


def test_a_paired_phone_comes_online_after_the_others_and_leaves_alone() -> None:
    paired = PairingState(phones=(ONE, TWO), online=(TWO.id,))
    both = PairingState(phones=(ONE, TWO), online=(TWO.id, ONE.id))
    came = phone_online(State().put(paired), PhoneOnline(ONE.id, True))
    left = phone_online(State().put(both), PhoneOnline(TWO.id, False))
    assert (came, left) == (
        Outcome(State().put(both)),
        Outcome(State().put(PairingState(phones=(ONE, TWO), online=(ONE.id,)))),
    )


def test_a_phone_that_is_not_paired_does_not_come_online() -> None:
    paired = State().put(PairingState(phones=(ONE,)))
    assert phone_online(paired, PhoneOnline(TWO.id, True)) == Outcome(paired)
