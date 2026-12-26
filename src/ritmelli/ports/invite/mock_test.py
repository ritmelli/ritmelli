from ritmelli.kernel import Event
from ritmelli.ports.invite.effects import (
    FindInvite,
    InviteFound,
    InviteRefused,
    InviteUnreached,
)
from ritmelli.ports.invite.mock import find_invite

CODE = "0123456789-abcdefghij"


def told(start: str) -> tuple[FindInvite, list[Event]]:
    asked = FindInvite(f"{start}-{CODE}")
    events: list[Event] = []
    find_invite(asked, events.append)
    return asked, events


def test_the_start_of_the_invite_picks_what_the_mock_answers() -> None:
    good, events = told("saturday")
    assert events == [InviteFound(good, place="Saturday crew / General", by="Ana")]
    expired, events = told("expired")
    assert events == [InviteRefused(expired)]
    offline, events = told("offline")
    assert events == [InviteUnreached(offline)]


def test_no_event_of_an_invite_shows_it() -> None:
    events = [*told("saturday")[1], *told("expired")[1], *told("offline")[1]]
    assert [event for event in events if CODE in repr(event)] == []
