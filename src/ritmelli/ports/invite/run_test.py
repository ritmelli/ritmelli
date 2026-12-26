from ritmelli.kernel import Event
from ritmelli.ports.invite.effects import FindInvite, InviteUnreached
from ritmelli.ports.invite.run import find_invite


def test_the_run_mode_says_that_no_answer_came_and_nothing_else() -> None:
    asked = FindInvite("saturday-0123456789abcdef")
    events: list[Event] = []
    find_invite(asked, events.append)
    assert events == [InviteUnreached(asked)]
