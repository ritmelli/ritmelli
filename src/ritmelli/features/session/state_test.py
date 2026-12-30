import json

from ritmelli.features.session.accept_session import AcceptSession
from ritmelli.features.session.decline_session import DeclineSession
from ritmelli.features.session.on_invite_found_test import INVITE
from ritmelli.features.session.state import Offer, SessionState
from ritmelli.kernel import Role, State
from ritmelli.kernel.codec import decode, encode
from ritmelli.kernel.state import visible


def test_both_answers_can_name_which_lookup_of_the_same_invite_the_pc_saw() -> None:
    for lookup_id in (1, 3):
        offer = Offer(INVITE, "Here", lookup_id=lookup_id)
        session = SessionState(offer=offer, next_lookup_id=lookup_id + 1)
        state = State().put(session)
        desk = json.loads(encode(visible(state, Role.PC)))["session"]
        assert "next_lookup_id" not in desk
        assert "offer" not in visible(state, Role.PHONE)["session"]
        answer = {"lookup_id": desk["offer"]["lookup_id"]}
        assert decode(DeclineSession, answer) == DeclineSession(lookup_id)
        join = {**answer, "invite": INVITE, "voice": True}
        assert decode(AcceptSession, join) == AcceptSession(INVITE, True, lookup_id)
