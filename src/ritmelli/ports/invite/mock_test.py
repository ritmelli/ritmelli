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
LONG_CODE = "0123456789_ABCDEFGHIJ-abcdefghijklm"
LANE = "session.offer"
REFUSED = (
    f"expired-{CODE}",
    "expired-Zyxwvu-9876543210",
    "expired",
    f"expired-{LONG_CODE}",
    f"expired--{CODE}",
)
UNREACHED = (
    f"offline-{CODE}",
    "offline-Zyxwvu-9876543210",
    "offline",
    f"offline-{LONG_CODE}",
    f"offline--{CODE}",
)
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
    f"monday-{CODE}",
)


def told(invite: str, lane: str | None) -> Event:
    asked = FindInvite(invite=invite, lane=lane)
    events: list[Event] = []
    find_invite(asked, events.append)
    [event] = events
    assert isinstance(event, InviteFound | InviteRefused | InviteUnreached)
    assert event.of is asked
    return event


def test_the_start_of_the_invite_picks_what_the_mock_answers() -> None:
    for lane in (None, LANE):
        for invite in FOUND * 2:
            asked = FindInvite(invite, lane=lane)
            found = InviteFound(asked, place="Saturday crew / General", by="Ana")
            assert told(invite, lane) == found
        for invite in REFUSED * 2:
            assert told(invite, lane) == InviteRefused(FindInvite(invite, lane=lane))
        for invite in UNREACHED * 2:
            assert told(invite, lane) == InviteUnreached(FindInvite(invite, lane=lane))


def test_no_event_of_an_invite_shows_it(
    capfd: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(0)
    for lane in (None, LANE):
        for invite in (*FOUND, *REFUSED, *UNREACHED):
            shown = repr(told(invite, lane))
            assert CODE not in shown and invite not in shown
            assert f"(of=FindInvite({lane=})" in shown
    assert (capfd.readouterr(), caplog.records) == (("", ""), [])
