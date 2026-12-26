from itertools import product
from typing import get_args

from ritmelli.audio.effects import DuckMusic, ShareRawVoice
from ritmelli.features.mix.state import Duck, MixState
from ritmelli.features.session.on_session_ended import session_ended
from ritmelli.features.session.on_session_linked import session_linked
from ritmelli.features.session.on_session_lost import session_lost
from ritmelli.features.session.state import Current, Offer, SessionState, Status
from ritmelli.kernel import Message, Outcome, State, message
from ritmelli.ports.session.effects import (
    EndReason,
    OpenSession,
    SessionEnded,
    SessionLinked,
    SessionLost,
)

OPEN = OpenSession("saturday-0123456789abcdef", voice=True, lane="session.link")
QUIET = OpenSession("sunday-0123456789abcdef", voice=False, lane="session.link")
NEXT = Offer("monday-0123456789abcdef")
ON = SessionState(offer=NEXT, current=Current("Here", "on", voice=True))
LOST = SessionState(offer=NEXT, current=Current("Here", "lost", voice=True))
DUCKED = State().put(MixState(volume=0.25, ducked=Duck(9.0, 10000)))
LOUD = State().put(MixState(volume=0.25))
UP = DuckMusic(0.0, 0), ShareRawVoice(False)
SAID: dict[EndReason, str | None] = {
    "host_ended": None,
    "off": "session.ended.failed",
    "crashed": "session.ended.failed",
}


def because(reason: str) -> Message:
    return message("ritmelli.features.session", f"session.voice_blocked.{reason}")


def test_a_lost_session_that_links_is_on_again_with_the_voice_it_had() -> None:
    linked = session_linked(DUCKED.put(LOST), SessionLinked(OPEN))
    assert linked == Outcome(DUCKED.put(ON), effects=(ShareRawVoice(True),))


def test_a_link_shares_the_choice_of_now_and_leaves_the_reason_as_it_is() -> None:
    starts = product(
        get_args(Status), (True, False), (None, because("no_filter")), (OPEN, QUIET)
    )
    for status, voice, why, opened in starts:
        before = SessionState(current=Current("Here", status, voice, why))
        on = SessionState(current=Current("Here", "on", voice, why))
        linked = session_linked(LOUD.put(before), SessionLinked(opened))
        assert linked == Outcome(LOUD.put(on), effects=(ShareRawVoice(voice),))


def test_a_session_that_drops_stays_as_lost_with_the_music_back_up() -> None:
    dropped = session_lost(DUCKED.put(ON), SessionLost(OPEN))
    assert dropped == Outcome(LOUD.put(LOST), effects=UP)
    on = SessionState(current=Current("Here", "on", False, because("call_mute")))
    lost = SessionState(current=Current("Here", "lost", False, because("call_mute")))
    assert session_lost(DUCKED.put(on), SessionLost(QUIET)) == Outcome(
        LOUD.put(lost), effects=UP
    )


def test_an_end_says_why_unless_the_person_ended_it_and_the_music_is_back_up() -> None:
    ends = {
        reason: session_ended(DUCKED.put(ON), SessionEnded(OPEN, reason))
        for reason in get_args(EndReason)
    }
    keys = {reason: f"session.ended.{reason}" for reason in ends} | SAID
    texts = {
        reason: message("ritmelli.features.session", key, name="Here") if key else None
        for reason, key in keys.items()
    }
    assert ends == {
        reason: Outcome(LOUD.put(SessionState(offer=NEXT, ended=text)), effects=UP)
        for reason, text in texts.items()
    }


def test_a_link_or_an_end_with_no_session_on_changes_nothing() -> None:
    said = message("ritmelli.features.session", "session.ended.idle", name="Here")
    over = DUCKED.put(SessionState(ended=said))
    assert session_linked(over, SessionLinked(OPEN)) == Outcome(over)
    assert session_ended(over, SessionEnded(OPEN, "failed")) == Outcome(over)
