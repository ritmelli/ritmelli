from ritmelli.audio.effects import DuckMusic
from ritmelli.features.mix.state import Duck, MixState
from ritmelli.features.session.end_session import EndSession
from ritmelli.features.session.state import Current, Offer, SessionState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.session.effects import CloseSession
from ritmelli.testing import run, sent

STOPPED = CloseSession(lane="session.link"), DuckMusic(0.0, 0)


def test_the_session_closes_and_the_music_comes_back_to_its_volume() -> None:
    on = SessionState(ready=True, current=Current("Here", "on", voice=True))
    talking = State().put(on).put(MixState(ducked=Duck(12.0, 5000)))
    assert run(talking, sent(EndSession)) == Outcome(
        State().put(SessionState(ready=True)).put(MixState()), effects=STOPPED
    )


def test_with_no_session_it_answers_ok_and_the_offer_stays_on_the_screen() -> None:
    asked = State().put(SessionState(offer=Offer("an-invite"))).put(MixState())
    assert run(asked, EndSession()) == Outcome(asked, effects=STOPPED)
