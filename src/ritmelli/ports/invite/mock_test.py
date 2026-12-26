from string import ascii_letters, digits
from typing import Any, get_type_hints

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
PLACE = "Saturday crew / General"
SIGNS = f"{digits}{ascii_letters}_-"


def sized(start: str) -> list[str]:
    """Two texts of each size of an invite, different in each place after start."""
    codes = (f"{start}{SIGNS}", f"{start}{SIGNS[::-1]}")
    return [code[:size] for size in range(22, 65) for code in codes]


def near(word: str) -> list[str]:
    """Each start one letter away from word, except word with one more dash after it."""
    places, letters = range(len(word) + 1), f"{SIGNS} \t\n"
    longer = [word[:at] + more + word[at:] for at in places for more in letters]
    shorter = [word[:at] + word[at + 1 :] for at in places[:-1]]
    other = [
        short[:at] + one + short[at:]
        for at, short in enumerate(shorter)
        for one in letters
    ]
    starts = dict.fromkeys((*longer, *shorter, *other))
    return [f"{start}-{CODE}" for start in starts if start not in (word, f"{word}-")]


REFUSED = (
    f"expired-{CODE}",
    "expired-Zyxwvu-9876543210",
    "expired",
    f"expired-{LONG_CODE}",
    f"expired--{CODE}",
    *sized("expired-"),
)
UNREACHED = (
    f"offline-{CODE}",
    "offline-Zyxwvu-9876543210",
    "offline",
    f"offline-{LONG_CODE}",
    f"offline--{CODE}",
    *sized("offline-"),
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
    f"saturday_expired-{CODE}",
    f"saturday_offline-{CODE}",
    f"dropped-{CODE}",
    f"refused-{CODE}",
    f"unreachable-{CODE}",
    *sized("saturday-"),
    *sized("expiredX"),
    *sized("offlineX"),
    *sized(""),
    *(sign * 43 for sign in SIGNS),
    *near("expired"),
    *near("offline"),
)


def told(invite: str, **lane: str | None) -> Event:
    asked = FindInvite(invite=invite, **lane)
    events: list[Event] = []
    find_invite(asked, events.append)
    [event] = events
    assert isinstance(event, InviteFound | InviteRefused | InviteUnreached)
    assert event.of is asked
    assert (asked.invite, asked.lane) == (invite, lane.get("lane"))
    return event


def test_the_start_of_the_invite_picks_what_the_mock_answers(
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    recorded: list[dict[str, Any]],
) -> None:
    caplog.set_level(0)
    for lane in (None, LANE):
        for invite in (*FOUND, "") * 2:
            found = told(invite, lane=lane)
            asked = FindInvite(invite, lane=lane)
            assert found == InviteFound(asked, place=PLACE, by="Ana")
            assert isinstance(found, InviteFound)
            assert (found.place, found.by) == (PLACE, "Ana")
        for invite in REFUSED * 2:
            asked = FindInvite(invite, lane=lane)
            assert told(invite, lane=lane) == InviteRefused(asked)
        for invite in UNREACHED * 2:
            asked = FindInvite(invite, lane=lane)
            assert told(invite, lane=lane) == InviteUnreached(asked)
    for invite in (*FOUND, *REFUSED, *UNREACHED):
        assert told(invite) == told(invite, lane=None)
    assert (capfd.readouterr(), caplog.records, recorded) == (("", ""), [], [])


def test_no_event_of_an_invite_shows_it(
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    recorded: list[dict[str, Any]],
) -> None:
    caplog.set_level(0)
    for lane in (None, LANE):
        for invite in (*FOUND, *REFUSED, *UNREACHED):
            shown = repr(told(invite, lane=lane))
            assert CODE not in shown and invite not in shown
            assert f"(of=FindInvite({lane=})" in shown
    assert (capfd.readouterr(), caplog.records, recorded) == (("", ""), [], [])


def test_two_invites_give_the_same_text() -> None:
    for lane in (None, LANE):
        invites = (*FOUND, *REFUSED, *UNREACHED)
        asked = [FindInvite(invite, lane=lane) for invite in invites]
        found = [InviteFound(each, place=PLACE, by="Ana") for each in asked]
        refused = [InviteRefused(each) for each in asked]
        unreached = [InviteUnreached(each) for each in asked]
        for same in (asked, found, refused, unreached):
            assert len({f"{each!r} {each}" for each in same}) == 1


def test_the_kernel_reads_which_effect_each_event_answers() -> None:
    for event in (InviteFound, InviteRefused, InviteUnreached):
        assert get_type_hints(event)["of"] is FindInvite
