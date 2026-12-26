from typing import Any

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.invite.effects import FindInvite, InviteUnreached
from ritmelli.ports.invite.mock_test import FOUND, LANE, REFUSED, UNREACHED
from ritmelli.ports.invite.run import find_invite

INVITES = (
    "saturday-0123456789abcdef",
    "expired-0123456789abcdef",
    "offline-0123456789abcdef",
    "",
    *FOUND,
    *REFUSED,
    *UNREACHED,
)


def test_the_run_mode_says_that_no_answer_came_and_nothing_else(
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    recorded: list[dict[str, Any]],
) -> None:
    caplog.set_level(0)
    for invite in INVITES * 2:
        unnamed, named = FindInvite(invite=invite), FindInvite(invite, lane=LANE)
        for asked, lane in ((unnamed, None), (named, LANE)):
            events: list[Event] = []
            find_invite(asked, events.append)
            assert events == [InviteUnreached(asked)]
            [event] = events
            assert isinstance(event, InviteUnreached) and event.of is asked
            assert (asked.invite, asked.lane) == (invite, lane)
    assert (capfd.readouterr(), caplog.records, recorded) == (("", ""), [], [])
