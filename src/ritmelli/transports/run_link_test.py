from pathlib import Path

import pytest

from ritmelli.machine import single_instance
from ritmelli.transports import run
from ritmelli.transports.run_test import asked
from ritmelli.transports.run_test import first as first

INVITE = "saturday-0123"


@pytest.mark.parametrize(("taken", "raised"), [(True, [0]), (False, [])])
def test_a_link_the_open_app_takes_brings_its_window_and_a_refused_one_does_nothing(
    taken: bool,
    raised: list[object],
    first: list[object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def claim(_name: str, /) -> None:
        pass

    def offer(port: int, invite: str, /) -> bool:
        first.append((port, invite))
        return taken

    def bring_forward(port: int, /) -> bool:
        first.append(port)
        return True

    monkeypatch.setattr(single_instance, "claim", claim)
    monkeypatch.setattr(single_instance, "offer", offer)
    monkeypatch.setattr(single_instance, "bring_forward", bring_forward)
    assert run.opened(INVITE) == 0
    assert first == [(0, INVITE), *raised]


@pytest.mark.parametrize(("invite", "offers"), [(INVITE, [(200, INVITE)]), (None, [])])
def test_the_app_serves_before_it_gets_the_invite_and_shows_its_window_last(
    invite: str | None,
    offers: list[object],
    tmp_path: Path,
    first: list[object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def offer(port: int, given: str, /) -> bool:
        reply = asked(f"127.0.0.1:{port}", "GET", "/api/contract")
        first.append((reply.status, given))
        return False

    monkeypatch.setattr(single_instance, "offer", offer)
    assert run.opened(invite) == 0
    assert first == [*offers, ("/t/ritmelli/", "Ritmelli", tmp_path / "Ritmelli")]
