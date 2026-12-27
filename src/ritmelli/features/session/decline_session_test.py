from dataclasses import replace

from ritmelli.features.session.decline_session import DeclineSession
from ritmelli.features.session.offer_session_test import ON, OVER, SILENT, USED
from ritmelli.features.session.on_session_ended_test import LOUD
from ritmelli.features.session.state import Offer, SessionState
from ritmelli.kernel import Outcome
from ritmelli.testing import run, sent


def leaves(shown: SessionState) -> None:
    rest = LOUD.put(replace(shown, offer=None))
    assert run(LOUD.put(shown), DeclineSession()) == Outcome(rest)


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
    leaves(looking)
    leaves(replace(looking, ended=OVER))
    leaves(replace(joined, offer=looking.offer))
    leaves(replace(failed, offer=found))
    leaves(replace(looking, offer=used))
    leaves(replace(joined, offer=used))
    silent = Offer("offline-0123456789abcdef", error=SILENT)
    leaves(replace(looking, offer=silent))
    leaves(replace(failed, offer=silent))
    leaves(replace(joined, offer=silent))
    leaves(replace(joined, current=None))
    leaves(replace(failed, voice_ready=True))


def test_with_no_offer_on_the_screen_it_answers_ok_and_changes_nothing() -> None:
    joined = LOUD.put(SessionState(ready=True, current=ON))
    assert run(joined, DeclineSession()) == Outcome(joined)
    ended = LOUD.put(SessionState(ready=True, ended=OVER))
    assert run(ended, DeclineSession()) == Outcome(ended)
    leaves(SessionState(ready=True))
    leaves(SessionState(ready=True, voice_ready=True))
    leaves(SessionState(ready=True, voice_ready=True, ended=OVER))
