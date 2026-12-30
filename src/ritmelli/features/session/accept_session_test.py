from dataclasses import replace

from ritmelli.audio.effects import DuckMusic
from ritmelli.features.session.accept_session import AcceptSession
from ritmelli.features.session.on_session_ended_test import DUCKED, LOUD
from ritmelli.features.session.state import Current, Offer, SessionState
from ritmelli.kernel import Outcome, Rejected, State, message
from ritmelli.ports.session.effects import OpenSession
from ritmelli.testing import run, sent

SENT = sent(AcceptSession)
SPOKEN = replace(SENT, voice=True)
OFFER = Offer(SENT.invite, "Here", lookup_id=1)
ASKING = SessionState(offer=OFFER, next_lookup_id=2)
VOICED = OpenSession(SENT.invite, voice=True, lane="session.link")
SILENT = OpenSession(SENT.invite, voice=False, lane="session.link")


def test_it_leaves_the_session_before_with_the_music_back_up() -> None:
    before = Current("There", "on", voice=False)
    said = message("ritmelli.features.session", "session.ended.lost", name="There")
    asking = replace(ASKING, voice_ready=True, current=before, ended=said)
    here = Current("Here", "connecting", voice=True)
    assert run(DUCKED.put(asking), SPOKEN) == Outcome(
        LOUD.put(SessionState(voice_ready=True, current=here, next_lookup_id=2)),
        effects=(DuckMusic(0.0, 0), VOICED),
    )


def test_the_microphone_goes_only_when_asked_and_when_this_version_can() -> None:
    here = Current("Here", "connecting", voice=False)
    assert run(ASKING, SPOKEN) == Outcome(
        State().put(SessionState(current=here, next_lookup_id=2)), effects=(SILENT,)
    )
    assert run(replace(ASKING, voice_ready=True), SENT) == Outcome(
        State().put(SessionState(voice_ready=True, current=here, next_lookup_id=2)),
        effects=(SILENT,),
    )


def test_join_needs_the_same_lookup_invite_and_a_place() -> None:
    refused = Rejected("session.offer_changed")
    shown = State().put(ASKING)
    wrong = replace(SENT, invite="another-link")
    assert run(shown, wrong) == Outcome(shown, rejected=refused)
    missing = AcceptSession(SENT.invite, voice=True)
    assert run(shown, missing) == Outcome(shown, rejected=refused)
    unnumbered = State().put(SessionState(offer=Offer(SENT.invite, "Here")))
    assert run(unnumbered, missing) == Outcome(unnumbered, rejected=refused)
    looking = State().put(replace(ASKING, offer=replace(OFFER, place=None)))
    assert run(looking, SENT) == Outcome(looking, rejected=refused)
    joined = State().put(SessionState(current=Current("Here", "on", voice=False)))
    assert run(joined, SENT) == Outcome(joined, rejected=refused)
