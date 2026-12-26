import pytest

from ritmelli.transports import link, run

LINK = "ritmelli://session/saturday-0123456789abcdef"


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str | None]:
    invites: list[str | None] = []

    def keep(invite: str | None, /) -> int:
        invites.append(invite)
        return 0

    monkeypatch.setattr(run, "opened", keep)
    return invites


def test_a_session_link_opens_the_app_with_its_invite(
    opened: list[str | None],
) -> None:
    assert link.main([LINK]) == 0
    assert opened == ["saturday-0123456789abcdef"]


@pytest.mark.parametrize("args", [[], [LINK, "remove"], ["https://example.com/"]])
def test_anything_but_one_session_link_opens_nothing_and_is_not_repeated(
    args: list[str], opened: list[str | None], capsys: pytest.CaptureFixture[str]
) -> None:
    assert link.main(args) == 2
    assert opened == []
    assert capsys.readouterr() == ("", "--link takes one session link\n")
