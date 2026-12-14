from ritmelli.kernel import Event
from ritmelli.ports.http.effects import Get, Got, Post, Posted
from ritmelli.ports.http.mock import get, post


def test_the_mock_answers_each_post_with_204() -> None:
    sent = Post("http://127.0.0.1/", b"{}")
    events: list[Event] = []
    post(sent, events.append)
    assert events == [Posted(sent, 204)]


def test_the_mock_answers_each_get_with_204() -> None:
    sent = Get("http://127.0.0.1/")
    events: list[Event] = []
    get(sent, events.append)
    assert events == [Got(sent, 204)]
