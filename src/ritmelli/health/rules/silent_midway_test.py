from dataclasses import replace

from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.playback.state import Anchor
from ritmelli.health.rules.silent_midway import silent_midway
from ritmelli.health.rules.unasked_sound_test import PAUSED
from ritmelli.health.watch import Watch, shipped
from ritmelli.health.wrong_on_deck_test import DECK, PLAYING, heard, watch
from ritmelli.kernel import State
from ritmelli.ports.ffmpeg.tuning import FREEZE_S

STARVED = State().put(replace(DECK, status="loading"))
NEXT_LOADS = State().put(replace(DECK, status="loading", starting=True))


def test_a_deck_that_plays_and_stays_at_one_second_is_told_until_it_moves(
    recorded: Told,
) -> None:
    code = "playback.silent_midway"
    where = {"shelf": False, "youtube": True, "at_seconds": 20.0, "repeat": False}
    for silent in (PLAYING, STARVED):
        recorded.clear()
        froze = [(PLAYING, 19.0), (PLAYING, 20.0), *[(silent, 20.0)] * 6]
        watch(silent_midway, *froze)
        assert recorded == []
        watch(silent_midway, *froze, (silent, 20.0), (PLAYING, 20.4))
        assert [(each["code"], each["numbers"]) for each in recorded] == [
            (code, {"over": False, **where}),
            (code, {"over": True, "lasted_seconds": 7.0}),
        ]


def test_one_rule_alone_tells_a_deck_that_is_silent_for_a_minute(
    recorded: Told,
) -> None:
    told: list[list[str]] = []
    for silent in (STARVED, NEXT_LOADS):
        recorded.clear()
        seen = Watch(shipped())
        for at in range(60):
            seen.see(heard(at, silent, 20.0))
        told.append([each["code"] for each in recorded])
    assert told == [["playback.silent_midway"], ["playback.stuck_loading"]]


def test_short_waits_for_the_stream_and_a_pause_in_one_are_not_told(
    recorded: Told,
) -> None:
    watch(
        silent_midway,
        (PLAYING, 19.0),
        *[(STARVED, 20.0)] * 6,
        (PLAYING, 20.4),
        *[(STARVED, 21.0)] * 6,
        *[(STARVED, 21.4)] * 6,
        *[(PAUSED, 21.4)] * 6,
    )
    assert recorded == []


def test_each_seek_in_a_slow_stream_has_the_whole_wait(recorded: Told) -> None:
    first_read = int(FREEZE_S)
    again = State().put(replace(DECK, anchor=Anchor(288000, 0.0)))
    to_the_start = [(PLAYING, 0.0)] * (first_read + 1)
    and_again = [(again, 0.0)] * first_read
    watch(silent_midway, (PLAYING, 19.0), *to_the_start, *and_again, (again, 0.5))
    assert recorded == []


def test_a_deck_that_moves_or_does_not_play_is_not_silent_midway() -> None:
    idle, ended = (replace(DECK, status=each) for each in ("idle", "ended"))
    for quiet in (State().put(idle), State().put(ended), NEXT_LOADS, PAUSED):
        for now, before in ((PLAYING, quiet), (quiet, PLAYING)):
            assert silent_midway(heard(1, now, 20.0), heard(0, before, 20.0)) is None
    end = heard(0, PLAYING, 157.5)
    assert silent_midway(heard(1, PLAYING, 0.5), end) is None


def test_a_sound_that_stopped_as_a_whole_is_not_silent_midway() -> None:
    stopped = heard(1, PLAYING, 20.0)
    assert silent_midway(stopped._replace(at=2.0), stopped) is None
