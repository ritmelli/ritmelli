from ritmelli.kernel import Event
from ritmelli.ports.session.effects import (
    OpenSession,
    SessionEnded,
    SessionLinked,
    SessionLost,
    SessionVoiceChanged,
)
from ritmelli.ports.session.lines import event_of


def test_each_line_gives_its_event_with_the_session_itself() -> None:
    session = OpenSession("saturday-0123456789abcdef", voice=True)
    told: dict[str, Event] = {
        "linked": SessionLinked(of=session),
        "lost": SessionLost(of=session),
        "voice open": SessionVoiceChanged(of=session, blocked=None),
        "voice late": SessionVoiceChanged(of=session, blocked="late"),
        "ended host_left": SessionEnded(of=session, reason="host_left"),
        "ended crashed": SessionEnded(of=session, reason="crashed"),
        "ended later": SessionEnded(of=session, reason="failed"),
    }
    for line, expected in told.items():
        event = event_of(session, line)
        assert event == expected
        assert event is not None
        assert event.of is session


def test_any_other_line_gives_none() -> None:
    session = OpenSession("saturday-0123456789abcdef", voice=False)
    other = ("", "voice", "ended", "Linked", "linked linked", "voice open open")
    assert [event_of(session, line) for line in other] == [None] * len(other)
