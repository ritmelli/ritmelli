from dataclasses import replace

from ritmelli.features.session.offer_session import OfferSession
from ritmelli.features.session.state import Current, Offer, SessionState
from ritmelli.kernel import Outcome, Rejected, Result, State, message
from ritmelli.ports.invite.effects import FindInvite
from ritmelli.testing import run, sent

SENT = sent(OfferSession)
MADE_BY_THE_SERVER = "-AMZ_amz-AMZ_amz-AMZ_amz-AMZ_amz-AMZ_amz059"
SHORTEST = "z" * 22
LONGEST = "0" * 64
READY = SessionState(ready=True)
ON = Current("There", "on", voice=True)
OVER = message("ritmelli.features.session", "session.ended.idle", name="There")
USED = message("ritmelli.features.session", "session.invite_refused")
SILENT = message("ritmelli.features.session", "session.invite_unreached")


def asks(invite: str, rest: SessionState) -> Outcome[Result]:
    asked = State().put(replace(rest, offer=Offer(invite)))
    return Outcome(asked, effects=(FindInvite(invite, lane="session.offer"),))


def test_a_link_takes_the_screen_and_only_its_place_is_asked() -> None:
    assert run(READY, SENT) == asks(SENT.invite, READY)
    found = Offer(SENT.invite, "Here", "Ana")
    joined = SessionState(ready=True, voice_ready=True, offer=found, current=ON)
    assert run(joined, OfferSession(MADE_BY_THE_SERVER)) == asks(
        MADE_BY_THE_SERVER, joined
    )
    looking = SessionState(ready=True, offer=Offer(LONGEST), ended=OVER)
    assert run(looking, OfferSession(SHORTEST)) == asks(SHORTEST, READY)
    failed = SessionState(ready=True, offer=Offer(SHORTEST, error=USED), ended=OVER)
    assert run(failed, OfferSession(LONGEST)) == asks(LONGEST, READY)


def test_the_link_on_the_screen_is_asked_again_only_after_a_failure() -> None:
    looking = SessionState(ready=True, offer=Offer(SENT.invite), current=ON)
    assert run(looking, SENT) == Outcome(State().put(looking))
    found = Offer(SENT.invite, "Here", "Ana")
    shown = SessionState(ready=True, offer=found, ended=OVER)
    assert run(shown, SENT) == Outcome(State().put(shown))
    used = SessionState(ready=True, offer=Offer(SENT.invite, error=USED), ended=OVER)
    assert run(used, SENT) == asks(SENT.invite, READY)
    silent = SessionState(ready=True, offer=Offer(SENT.invite, error=SILENT))
    assert run(silent, SENT) == asks(SENT.invite, READY)


def test_a_link_before_sessions_open_or_with_no_invite_is_refused() -> None:
    off = State().put(SessionState(voice_ready=True, ended=OVER))
    closed: Outcome[Result] = Outcome(off, rejected=Rejected("session.not_ready"))
    assert run(off, SENT) == closed
    assert run(off, OfferSession("")) == closed
    asking = SessionState(ready=True, offer=Offer(LONGEST, "Here", "Ana"), current=ON)
    on = State().put(asking)
    refused: Outcome[Result] = Outcome(on, rejected=Rejected("session.bad_invite"))
    assert run(on, OfferSession("z" * 21)) == refused
    assert run(on, OfferSession("0" * 65)) == refused
    assert run(on, OfferSession("saturday:0123456789abcdef")) == refused
    assert run(on, OfferSession("sábado-0123456789abcdef")) == refused
    assert run(on, OfferSession(f"{SENT.invite}\n")) == refused
