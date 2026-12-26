from dataclasses import replace

from ritmelli.features.session.offer_session_test import ON, OVER, SILENT, USED
from ritmelli.features.session.on_invite_found import invite_found
from ritmelli.features.session.on_invite_refused import invite_refused
from ritmelli.features.session.on_invite_unreached import invite_unreached
from ritmelli.features.session.on_session_ended_test import LOUD
from ritmelli.features.session.state import Offer, SessionState
from ritmelli.kernel import Outcome, Result
from ritmelli.ports.invite.effects import (
    FindInvite,
    InviteFound,
    InviteRefused,
    InviteUnreached,
)

INVITE = "saturday-0123456789abcdef"
FIND = FindInvite(INVITE, lane="session.offer")
FOUND = InviteFound(FIND, "Saturday crew / General", "Ana")
LOOKING = SessionState(ready=True, offer=Offer(INVITE))
JOINED = SessionState(ready=True, voice_ready=True, offer=Offer(INVITE), current=ON)
ENDED = SessionState(ready=True, offer=Offer(INVITE), ended=OVER)


def shown(before: SessionState, offer: Offer) -> Outcome[Result]:
    return Outcome(LOUD.put(replace(before, offer=offer)))


def test_the_place_and_who_made_the_invite_go_to_the_offer_as_they_came() -> None:
    named = Offer(INVITE, "Saturday crew / General", "Ana")
    assert invite_found(LOUD.put(LOOKING), FOUND) == shown(LOOKING, named)
    invisible = InviteFound(FIND, "Turma do sábado", "\u200b")
    unseen = Offer(INVITE, "Turma do sábado", "\u200b")
    assert invite_found(LOUD.put(JOINED), invisible) == shown(JOINED, unseen)
    place, by = f"\u200b{'m' * 99}", f"João {'Z' * 95}"
    longest = invite_found(LOUD.put(ENDED), InviteFound(FIND, place, by))
    assert longest == shown(ENDED, Offer(INVITE, place, by))
    alone = replace(LOOKING, voice_ready=True)
    assert invite_found(LOUD.put(alone), FOUND) == shown(alone, named)


def test_each_failure_goes_to_the_offer_with_its_own_text() -> None:
    used = Offer(INVITE, error=USED)
    asked = LOUD.put(ENDED)
    assert invite_refused(asked, InviteRefused(FIND)) == shown(ENDED, used)
    silent = Offer(INVITE, error=SILENT)
    asked = LOUD.put(JOINED)
    assert invite_refused(asked, InviteRefused(FIND)) == shown(JOINED, used)
    assert invite_unreached(asked, InviteUnreached(FIND)) == shown(JOINED, silent)
    asked = LOUD.put(ENDED)
    assert invite_unreached(asked, InviteUnreached(FIND)) == shown(ENDED, silent)


def test_an_answer_after_the_person_declined_brings_no_offer_back() -> None:
    joined = LOUD.put(SessionState(ready=True, current=ON))
    assert invite_found(joined, FOUND) == Outcome(joined)
    for asked in (LOOKING, ENDED, JOINED):
        declined = LOUD.put(replace(asked, offer=None))
        assert invite_found(declined, FOUND) == Outcome(declined)
        assert invite_refused(declined, InviteRefused(FIND)) == Outcome(declined)
        assert invite_unreached(declined, InviteUnreached(FIND)) == Outcome(declined)
    alone = LOUD.put(SessionState(ready=True, voice_ready=True))
    assert invite_found(alone, FOUND) == Outcome(alone)
