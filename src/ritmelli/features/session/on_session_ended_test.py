from typing import get_args

from ritmelli.audio.effects import DuckMusic
from ritmelli.features.mix.state import Duck, MixState
from ritmelli.features.session.on_session_ended import session_ended
from ritmelli.features.session.on_session_linked import session_linked
from ritmelli.features.session.on_session_lost import session_lost
from ritmelli.features.session.state import Current, Offer, SessionState
from ritmelli.kernel import Outcome, State, message
from ritmelli.ports.session.effects import (
    EndReason,
    OpenSession,
    SessionEnded,
    SessionLinked,
    SessionLost,
)

OPEN = OpenSession("saturday-0123456789abcdef", voice=True, lane="session.link")
NEXT = Offer("monday-0123456789abcdef")
JOINING = SessionState(offer=NEXT, current=Current("Here", "connecting", voice=True))
ON = SessionState(offer=NEXT, current=Current("Here", "on", voice=True))
LOST = SessionState(offer=NEXT, current=Current("Here", "lost", voice=True))
DUCKED = State().put(MixState(ducked=Duck(9.0, 10000)))
LOUD = State().put(MixState())
UP = (DuckMusic(0.0, 0),)
SAID: dict[EndReason, str | None] = {
    "host_ended": None,
    "host_left": "session.ended.host_left",
    "call_ended": "session.ended.call_ended",
    "replaced": "session.ended.replaced",
    "expired": "session.ended.expired",
    "refused": "session.ended.refused",
    "stopped": "session.ended.stopped",
    "limit": "session.ended.limit",
    "idle": "session.ended.idle",
    "restart": "session.ended.restart",
    "failed": "session.ended.failed",
    "outdated": "session.ended.outdated",
    "unreachable": "session.ended.unreachable",
    "lost": "session.ended.lost",
    "off": "session.ended.failed",
    "crashed": "session.ended.failed",
}


def test_a_session_that_links_is_on_also_when_it_was_lost() -> None:
    linked = SessionLinked(OPEN)
    assert session_linked(DUCKED.put(JOINING), linked) == Outcome(DUCKED.put(ON))
    assert session_linked(LOUD.put(LOST), linked) == Outcome(LOUD.put(ON))


def test_a_session_that_drops_stays_as_lost_with_the_music_back_up() -> None:
    dropped = session_lost(DUCKED.put(ON), SessionLost(OPEN))
    assert dropped == Outcome(LOUD.put(LOST), effects=UP)


def test_an_end_says_why_unless_the_person_ended_it_and_the_music_is_back_up() -> None:
    ends = {
        reason: session_ended(DUCKED.put(ON), SessionEnded(OPEN, reason))
        for reason in get_args(EndReason)
    }
    texts = {
        reason: message("ritmelli.features.session", key, name="Here") if key else None
        for reason, key in SAID.items()
    }
    assert ends == {
        reason: Outcome(LOUD.put(SessionState(offer=NEXT, ended=text)), effects=UP)
        for reason, text in texts.items()
    }


def test_with_no_session_on_an_event_of_one_changes_nothing() -> None:
    said = message("ritmelli.features.session", "session.ended.idle", name="Here")
    over = DUCKED.put(SessionState(ended=said))
    assert session_linked(over, SessionLinked(OPEN)) == Outcome(over)
    assert session_ended(over, SessionEnded(OPEN, "failed")) == Outcome(over)
