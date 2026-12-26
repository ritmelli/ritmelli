from ritmelli.machine.url_scheme import invite_in


def test_the_invite_is_what_follows_the_session_address() -> None:
    assert invite_in("ritmelli://session/saturday-0123") == "saturday-0123"


def test_a_link_to_anything_else_has_no_invite() -> None:
    assert invite_in("ritmelli://settings/saturday-0123") is None
