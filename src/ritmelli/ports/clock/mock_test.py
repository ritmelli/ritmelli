import pytest

from ritmelli.kernel import Event
from ritmelli.ports.clock.effects import Wait
from ritmelli.ports.clock.mock import wait, waits


@pytest.fixture(scope="module")
def wait_from_an_earlier_test() -> None:
    waits.append(Wait(2.0))


@pytest.mark.usefixtures("wait_from_an_earlier_test")
def test_the_mock_keeps_each_wait_and_never_fires_it() -> None:
    assert waits == []
    events: list[Event] = []
    wait(Wait(300.0), events.append)
    assert (waits, events) == ([Wait(300.0)], [])
