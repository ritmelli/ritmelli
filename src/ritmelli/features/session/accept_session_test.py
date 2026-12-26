from ritmelli.audio.effects import DuckMusic
from ritmelli.features.mix.state import Duck, MixState
from ritmelli.features.session.accept_session import AcceptSession
from ritmelli.features.session.state import Current, Offer, SessionState
from ritmelli.kernel import Outcome, Rejected, State, message
from ritmelli.ports.session.effects import OpenSession
from ritmelli.testing import run, sent

SENT = sent(AcceptSession)
SPOKEN = AcceptSession(SENT.invite, voice=True)
OFFER = Offer(SENT.invite, "Here", "Ana")
VOICED = OpenSession(SENT.invite, voice=True, lane="session.link")
SILENT = OpenSession(SENT.invite, voice=False, lane="session.link")


def test_it_leaves_the_session_before_with_the_music_back_up() -> None:
    before = Current("There", "on", voice=False)
    said = message("ritmelli.features.session", "session.ended.lost", name="There")
    asking = SessionState(voice_ready=True, offer=OFFER, current=before, ended=said)
    here = Current("Here", "connecting", voice=True)
    ducking = State().put(asking).put(MixState(ducked=Duck(9.0, 10000)))
    assert run(ducking, SPOKEN) == Outcome(
        State().put(SessionState(voice_ready=True, current=here)).put(MixState()),
        effects=(DuckMusic(0.0, 0), VOICED),
    )


def test_the_microphone_goes_only_when_asked_and_when_this_version_can() -> None:
    here = Current("Here", "connecting", voice=False)
    assert run(SessionState(offer=OFFER), SPOKEN) == Outcome(
        State().put(SessionState(current=here)), effects=(SILENT,)
    )
    assert run(SessionState(voice_ready=True, offer=OFFER), SENT) == Outcome(
        State().put(SessionState(voice_ready=True, current=here)), effects=(SILENT,)
    )


def test_an_offer_of_another_invite_or_with_no_place_yet_is_refused() -> None:
    refused = Rejected("session.offer_changed")
    changed = State().put(SessionState(offer=Offer("another-link", "There", "Bia")))
    assert run(changed, SENT) == Outcome(changed, rejected=refused)
    looking = State().put(SessionState(offer=Offer(SENT.invite)))
    assert run(looking, SENT) == Outcome(looking, rejected=refused)
