from ritmelli.ports.session.commands_test import DONE, Child, reply
from ritmelli.ports.session.commands_test import child as child

OK = "ok"
MANY = "session.too_many"


def test_a_burst_of_commands_goes_and_then_so_many_a_second(child: Child) -> None:
    assert child.each(*["volume"] * 41, "skip", "request") == [*[OK] * 40, *[MANY] * 3]
    assert len(child.asked) == 40
    child.now += 1.05
    assert child.each(*["volume"] * 11) == [*[OK] * 10, MANY]
    child.now += 3600
    assert child.each(*["volume"] * 41) == [*[OK] * 40, MANY]


def test_requests_have_a_pace_and_a_refused_one_costs_nothing(child: Child) -> None:
    assert child.each(*["request"] * 50) == [*[OK] * 6, *[MANY] * 44]
    assert child.each("volume") == [OK]
    child.now += 60.5
    assert child.each(*["request"] * 5) == [*[OK] * 4, MANY]
    assert child.times("request") == 10


def test_every_kind_of_song_change_shares_one_pace(child: Child) -> None:
    changes = ["skip", "play_queued", "previous", "play"]
    assert child.each(*changes, "skip", *changes) == [*[OK] * 5, *[MANY] * 4]
    assert child.each("volume", "pause", "request") == [OK] * 3
    child.now += 27.5
    assert child.each(*["skip"] * 5) == [*[OK] * 4, MANY]


def test_a_request_past_the_limit_never_runs_later(child: Child) -> None:
    child.held = {"request"}
    assert child.each(*["request"] * 10) == [MANY] * 6
    assert child.each("pause") == [OK]
    child.release()
    assert child.times("request") == 4
    assert child.each(*["request"] * 3) == [OK, OK, MANY]


def test_commands_in_progress_hold_back_no_request(child: Child) -> None:
    child.held = {"volume"}
    assert child.each(*["volume"] * 9, "pause") == [MANY] * 2
    assert child.each("request") == [OK]
    assert child.times("volume") == 8


def test_a_reply_is_kept_and_a_command_in_progress_outlives_it(child: Child) -> None:
    child.held = {"skip"}
    child.take("a1", "skip")
    child.take("a2", "pause")
    child.each(*["stop"] * 499)
    child.take("a2", "pause")
    assert (child.said[-1], child.times("pause")) == (reply("a2", DONE), 1)
    child.each("stop")
    child.take("a2", "pause")
    child.take("a1", "skip")
    assert (child.times("pause"), child.times("skip")) == (2, 1)
