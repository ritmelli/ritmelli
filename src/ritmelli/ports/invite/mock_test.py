import pytest

from ritmelli.kernel import Event
from ritmelli.ports.invite.effects import (
    FindInvite,
    InviteFound,
    InviteRefused,
    InviteUnreached,
)
from ritmelli.ports.invite.mock import find_invite

CODE = "0123456789-abcdefghij"
REFUSED = (f"expired-{CODE}", "expired")
UNREACHED = (f"offline-{CODE}", "offline")
FOUND = (
    f"saturday-{CODE}",
    "0123456789_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef",
    f"expiredX-{CODE}",
    f"offlineX-{CODE}",
    f"expire-{CODE}",
    f"offlin-{CODE}",
    f"Expired-{CODE}",
    f"Offline-{CODE}",
    f"EXPIRED-{CODE}",
    f"OFFLINE-{CODE}",
    f" expired-{CODE}",
    f" offline-{CODE}",
    f"expired -{CODE}",
    f"offline -{CODE}",
    f"expired_{CODE}",
    f"offline_{CODE}",
    f"-expired-{CODE}",
    f"-offline-{CODE}",
    "saturday-expired",
    "saturday-offline",
)


def told(invite: str) -> Event:
    asked = FindInvite(invite=invite)
    events: list[Event] = []
    find_invite(asked, events.append)
    [event] = events
    assert isinstance(event, InviteFound | InviteRefused | InviteUnreached)
    assert event.of is asked
    return event


def test_the_start_of_the_invite_picks_what_the_mock_answers() -> None:
    for invite in FOUND * 2:
        asked = FindInvite(invite)
        found = InviteFound(asked, place="Saturday crew / General", by="Ana")
        assert told(invite) == found
    for invite in REFUSED:
        assert told(invite) == InviteRefused(FindInvite(invite))
    for invite in UNREACHED:
        assert told(invite) == InviteUnreached(FindInvite(invite))


def test_no_event_of_an_invite_shows_it(capsys: pytest.CaptureFixture[str]) -> None:
    for invite in (*FOUND, *REFUSED, *UNREACHED):
        shown = repr((told(invite), capsys.readouterr()))
        assert CODE not in shown and invite not in shown
