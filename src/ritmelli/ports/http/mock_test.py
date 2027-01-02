from ritmelli.kernel import Event
from ritmelli.ports.http.effects import Get, Got
from ritmelli.ports.http.mock import get


def test_the_mock_answers_each_get_with_204() -> None:
    sent = Get("http://127.0.0.1/")
    events: list[Event] = []
    get(sent, events.append)
    assert events == [Got(sent, 204)]
