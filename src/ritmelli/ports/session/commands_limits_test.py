import pytest

from ritmelli.ports.session.commands import Clogged
from ritmelli.ports.session.commands_test import DONE, Child, command, refused, reply
from ritmelli.ports.session.commands_test import child as child

OK = "ok"
MANY = "session.too_many"
NOT_OFFERED = "session.not_offered"


def test_a_request_past_the_limit_never_runs_later(child: Child) -> None:
    child.held = {"request", "volume"}
    sent = [*["request"] * 10, "pause", *["volume"] * 5]
    assert child.each(*sent) == [*[MANY] * 6, OK]
    assert child.paced == [*["request"] * 4, "pause", *["volume"] * 5]
    child.set(child.released)
    child.take("n5", "request")
    assert child.said[-1] == reply("n5", refused(MANY, 7))
    assert child.ran().count("request") == 4


def test_commands_in_progress_hold_back_no_request(child: Child) -> None:
    child.held = {"duck", "volume"}
    assert child.each(*["duck", "volume"] * 4, "volume", "pause") == [MANY] * 2
    assert child.each("request") == [OK]


def test_the_pace_is_asked_last_and_what_it_refuses_does_not_run(child: Child) -> None:
    child.allowed = False
    assert child.each("stop", "pause") == [NOT_OFFERED, MANY]
    assert (child.paced, child.asked) == (["pause"], [])


def test_what_ran_and_what_was_refused_are_kept_apart(child: Child) -> None:
    child.held, child.answers = {"request"}, {"duck": Exception()}
    names = ("request", "skip", "duck", "stop")
    sent = [command(name, name, {}) for name in names]
    child.together(*sent)
    first = child.said[:]
    child.rev = 8
    child.each(*["stop"] * 499, *["pause"] * 498)
    child.together(*sent)
    assert child.said[-3:] == first
    assert [child.ran().count(name) for name in names] == [1, 1, 1, 0]
    child.each("stop", "pause")
    child.together(*reversed(sent))
    assert child.said[-3] == reply("stop", refused(NOT_OFFERED, 8))
    assert [child.ran().count(name) for name in names] == [1, 2, 1, 0]


def test_only_a_link_that_takes_nothing_stops_the_next_command(child: Child) -> None:
    child.held = {"request"}
    child.take("a1", "request")
    sent = [command(f"b{n}", ("volume", "stop")[n % 2], {}) for n in range(100)]
    child.together(*sent[:50] * 9)
    child.drains.clear()
    child.together(*sent)
    child.take("a1", "request")
    for id_, name in (("a2", "skip"), ("a2", "stop"), ("b0", "volume")):
        with pytest.raises(ConnectionError) as raised:
            child.take(id_, name)
        assert raised.type is Clogged
        child.set(child.released)
    assert (len(child.tasks), child.paced.count("skip")) == (101, 0)
    child.set(child.drains)
    child.linked = False
    child.together(*sent)
    child.linked = True
    child.take("a2", "skip")
    child.take("a1", "request")
    assert child.said[550:] == [reply(id_, DONE) for id_ in ("a1", "a2", "a1")]
    assert child.ran() == ["request", *["volume"] * 50, "skip"]
