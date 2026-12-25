import pytest

from ritmelli.machine import single_instance
from ritmelli.machine.single_instance_test import GARBAGE, SERVER, Opening

OFFERED = ("/api/command/offer_session", b'{"invite": "saturday-0123"}')


@pytest.mark.parametrize(
    ("answers", "asked", "taken"),
    [
        ([GARBAGE, GARBAGE, 409, 200], 3, False),
        ([200, 409], 1, True),
        ([GARBAGE] * 50, 40, True),
    ],
)
def test_a_link_is_offered_until_the_first_answer_and_only_an_answer_refuses_it(
    answers: list[int], asked: int, taken: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [0.0]

    def slept(seconds: float) -> None:
        clock.append(clock[-1] + seconds)

    monkeypatch.setattr(single_instance.time, "monotonic", lambda: clock[-1])
    monkeypatch.setattr(single_instance.time, "sleep", slept)
    Opening.answers[:] = answers
    Opening.asked.clear()
    assert single_instance.offer(SERVER.server_port, "saturday-0123") is taken
    assert Opening.asked == [OFFERED] * asked
