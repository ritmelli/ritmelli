from ritmelli.kernel import Event
from ritmelli.ports.session.effects import (
    CloseSession,
    EndReason,
    OpenSession,
    SessionEnded,
    SessionLinked,
    SessionLost,
    SetSessionVoice,
)
from ritmelli.ports.session.mock import close_session, open_session, set_session_voice

REASONS: tuple[EndReason, ...] = (
    "host_ended",
    "host_left",
    "call_ended",
    "replaced",
    "expired",
    "refused",
    "stopped",
    "limit",
    "idle",
    "restart",
    "failed",
    "outdated",
    "unreachable",
    "lost",
    "off",
    "crashed",
)


def told(start: str) -> tuple[OpenSession, list[Event]]:
    asked = OpenSession(f"{start}-0123456789abcdefghij", voice=False)
    events: list[Event] = []
    open_session(asked, events.append)
    return asked, events


def test_a_session_links_and_the_start_of_the_invite_can_drop_it() -> None:
    on, events = told("saturday")
    assert events == [SessionLinked(on)]
    dropped, events = told("dropped")
    assert events == [SessionLinked(dropped), SessionLost(dropped)]


def test_a_reason_at_the_start_of_the_invite_ends_the_session_with_it() -> None:
    ends = [told(reason) for reason in REASONS]
    assert [events for _, events in ends] == [
        [SessionLinked(asked), SessionEnded(asked, reason)]
        for (asked, _), reason in zip(ends, REASONS, strict=True)
    ]


def test_the_microphone_and_the_end_answer_nothing() -> None:
    events: list[Event] = []
    set_session_voice(SetSessionVoice(on=True), events.append)
    close_session(CloseSession(), events.append)
    assert events == []
