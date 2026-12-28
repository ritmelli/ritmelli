from dataclasses import replace

from ritmelli.features.session.accept_session import AcceptSession
from ritmelli.features.session.decline_session import DeclineSession
from ritmelli.features.session.offer_session import OfferSession
from ritmelli.features.session.offer_session_test import ON, OVER, SILENT, USED
from ritmelli.features.session.on_invite_found import invite_found
from ritmelli.features.session.on_invite_found_test import INVITE
from ritmelli.features.session.on_session_ended_test import DUCKED, LOUD
from ritmelli.features.session.state import Offer, SessionState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.ports.invite.effects import FindInvite, InviteFound
from ritmelli.testing import run, sent

MONDAY = "monday-0123456789abcdef"
CHANGED = Rejected("session.offer_changed")


def leaves(shown: SessionState) -> None:
    rest = LOUD.put(replace(shown, offer=None))
    assert run(LOUD.put(shown), DeclineSession(1)) == Outcome(rest)


def test_the_offer_leaves_the_screen_and_the_rest_of_the_session_stays() -> None:
    found = Offer(MONDAY, "Here", "Ana", lookup_id=1)
    ready = SessionState(ready=True, next_lookup_id=2)
    joined = replace(ready, voice_ready=True, offer=found, current=ON)
    assert run(LOUD.put(joined), sent(DeclineSession)) == Outcome(
        LOUD.put(replace(ready, voice_ready=True, current=ON))
    )
    used = Offer("expired-0123456789abcdef", error=USED, lookup_id=1)
    failed = replace(ready, offer=used, ended=OVER)
    leaves(failed)
    looking = replace(ready, offer=Offer(MONDAY, lookup_id=1))
    leaves(looking)
    leaves(replace(looking, ended=OVER))
    leaves(replace(joined, offer=looking.offer))
    leaves(replace(failed, offer=found))
    leaves(replace(looking, offer=used))
    leaves(replace(joined, offer=used))
    silent = Offer("offline-0123456789abcdef", error=SILENT, lookup_id=1)
    leaves(replace(looking, offer=silent))
    leaves(replace(failed, offer=silent))
    leaves(replace(joined, offer=silent))
    leaves(replace(joined, current=None))
    leaves(replace(failed, voice_ready=True))


def test_decline_needs_an_offer_and_a_positive_lookup_id() -> None:
    joined = LOUD.put(SessionState(ready=True, current=ON))
    assert run(joined, DeclineSession(1)) == Outcome(joined, rejected=CHANGED)
    ended = LOUD.put(SessionState(ready=True, ended=OVER))
    assert run(ended, DeclineSession()) == Outcome(ended, rejected=CHANGED)
    old = LOUD.put(SessionState(offer=Offer(INVITE)))
    assert run(old, DeclineSession(0)) == Outcome(old, rejected=CHANGED)
    shown = LOUD.put(SessionState(offer=Offer(INVITE, lookup_id=1)))
    assert run(shown, DeclineSession()) == Outcome(shown, rejected=CHANGED)


def offered(state: State, invite: str, lookup_id: int) -> State:
    asked = run(state, OfferSession(invite))
    find = asked.effects[0]
    assert isinstance(find, FindInvite)
    found = invite_found(asked.state, InviteFound(find, "Here", "Ana")).state
    expected = Offer(invite, "Here", "Ana", lookup_id=lookup_id)
    assert found[SessionState].offer == expected
    return found


def test_neither_answer_can_act_on_another_offer_even_of_the_same_invite() -> None:
    start = DUCKED.put(SessionState(ready=True, voice_ready=True, current=ON))
    first = offered(start, INVITE, 1)
    join = AcceptSession(INVITE, voice=True, lookup_id=1)
    decline = DeclineSession(1)
    other = offered(first, MONDAY, 2)
    assert run(other, join) == Outcome(other, rejected=CHANGED)
    assert run(other, decline) == Outcome(other, rejected=CHANGED)
    again = offered(other, INVITE, 3)
    assert run(again, join) == Outcome(again, rejected=CHANGED)
    assert run(again, decline) == Outcome(again, rejected=CHANGED)
    dismissed = start.put(replace(start[SessionState], next_lookup_id=4))
    assert run(again, DeclineSession(3)) == Outcome(dismissed)
    offered(dismissed, INVITE, 4)
