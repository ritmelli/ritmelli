import pytest

from ritmelli.kernel import Event
from ritmelli.ports.invite.effects import FindInvite, InviteUnreached
from ritmelli.ports.invite.run import find_invite

INVITES = (
    "saturday-0123456789abcdef",
    "expired-0123456789abcdef",
    "offline-0123456789abcdef",
    "0123456789_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef",
)


def test_the_run_mode_says_that_no_answer_came_and_nothing_else(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for invite in INVITES * 2:
        asked = FindInvite(invite=invite)
        events: list[Event] = []
        find_invite(asked, events.append)
        assert events == [InviteUnreached(asked)]
        [event] = events
        assert isinstance(event, InviteUnreached) and event.of is asked
    assert capsys.readouterr() == ("", "")
