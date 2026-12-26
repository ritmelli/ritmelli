from ritmelli.features.session.decline_session import DeclineSession
from ritmelli.features.session.offer_session_test import ON, OVER, USED
from ritmelli.features.session.on_session_ended_test import LOUD
from ritmelli.features.session.state import Offer, SessionState
from ritmelli.kernel import Outcome
from ritmelli.testing import run, sent


def test_the_offer_leaves_the_screen_and_the_rest_of_the_session_stays() -> None:
    found = Offer("monday-0123456789abcdef", "Here", "Ana")
    joined = SessionState(ready=True, voice_ready=True, offer=found, current=ON)
    assert run(LOUD.put(joined), sent(DeclineSession)) == Outcome(
        LOUD.put(SessionState(ready=True, voice_ready=True, current=ON))
    )
    used = Offer("expired-0123456789abcdef", error=USED)
    failed = SessionState(ready=True, offer=used, ended=OVER)
    assert run(LOUD.put(failed), DeclineSession()) == Outcome(
        LOUD.put(SessionState(ready=True, ended=OVER))
    )
    looking = SessionState(ready=True, offer=Offer("monday-0123456789abcdef"))
    assert run(LOUD.put(looking), DeclineSession()) == Outcome(
        LOUD.put(SessionState(ready=True))
    )


def test_with_no_offer_on_the_screen_it_answers_ok_and_changes_nothing() -> None:
    joined = LOUD.put(SessionState(ready=True, current=ON))
    assert run(joined, DeclineSession()) == Outcome(joined)
