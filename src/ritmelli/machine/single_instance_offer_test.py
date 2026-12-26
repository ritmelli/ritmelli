import http.client

import pytest

from ritmelli.machine import single_instance
from ritmelli.machine.single_instance_test import GARBAGE, NAME, SERVER, Opening

OFFERED = ("/api/command/offer_session", b'{"invite": "saturday-0123"}')
NEVER = 99


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    now = [0.0]

    def slept(seconds: float) -> None:
        assert seconds >= 0
        now.append(now[-1] + seconds)

    monkeypatch.setattr(single_instance.time, "monotonic", lambda: now[-1])
    monkeypatch.setattr(single_instance.time, "sleep", slept)
    return now


@pytest.mark.parametrize(
    ("answers", "closes_at", "asked", "taken"),
    [
        ([GARBAGE, GARBAGE, 409, 200], NEVER, 3, False),
        ([200, 409], NEVER, 1, True),
        ([GARBAGE] * 50, NEVER, 40, True),
        ([GARBAGE] * 50, 1.0, 3, None),
        ([GARBAGE] * 50, 19.75, 40, None),
    ],
)
def test_a_link_is_offered_until_the_app_answers_or_closes_and_only_an_answer_refuses_it(
    answers: list[int],
    closes_at: float,
    asked: int,
    taken: bool | None,
    clock: list[float],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def claim(name: str, /) -> str | None:
        return name if clock[-1] >= closes_at and name == NAME else None

    monkeypatch.setattr(single_instance, "claim", claim)
    Opening.answers[:] = answers
    Opening.asked.clear()
    given = single_instance.offer(SERVER.server_port, "saturday-0123", NAME)
    assert (given, Opening.asked) == (taken, [OFFERED] * asked)


def test_an_app_that_takes_a_link_and_never_answers_holds_it_only_for_the_wait(
    clock: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    def times_out_late(connection: http.client.HTTPConnection, *_: str) -> None:
        clock.append(clock[-1] + (connection.timeout or 0) + 0.25)
        raise TimeoutError

    def claim(_name: str, /) -> None:
        pass

    monkeypatch.setattr(http.client.HTTPConnection, "request", times_out_late)
    monkeypatch.setattr(single_instance, "claim", claim)
    assert single_instance.offer(SERVER.server_port, "saturday-0123", NAME) is True
    assert clock[-1] == single_instance.LINK_WAIT + 0.25
