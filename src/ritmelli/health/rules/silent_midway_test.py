from dataclasses import replace

from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.playback.state import Anchor
from ritmelli.features.window.state import WindowState
from ritmelli.health.rules.silent_midway import silent_midway
from ritmelli.health.wrong_on_deck_test import DECK, PLAYING, heard, watch
from ritmelli.kernel import State
from ritmelli.ports.ffmpeg.tuning import FREEZE_S


def test_a_deck_that_plays_and_stays_at_one_second_is_told_until_it_moves(
    recorded: Told,
) -> None:
    froze = [(PLAYING, 19.0), *[(PLAYING, 20.0)] * 7]
    watch(silent_midway, *froze)
    assert recorded == []
    watch(silent_midway, *froze, (PLAYING, 20.0), (PLAYING, 20.4))
    code = "playback.silent_midway"
    where = {"shelf": False, "youtube": True, "at_seconds": 20.0, "repeat": False}
    assert [(each["code"], each["numbers"]) for each in recorded] == [
        (code, {"over": False, **where}),
        (code, {"over": True, "lasted_seconds": 7.0}),
    ]


def test_each_seek_in_a_slow_stream_has_the_whole_wait(recorded: Told) -> None:
    first_read = int(FREEZE_S)
    again = State().put(replace(DECK, anchor=Anchor(288000, 0.0)))
    to_the_start = [(PLAYING, 0.0)] * (first_read + 1)
    and_again = [(again, 0.0)] * first_read
    watch(silent_midway, (PLAYING, 19.0), *to_the_start, *and_again, (again, 0.5))
    assert recorded == []


def test_a_deck_that_moves_closes_or_does_not_play_is_not_silent_midway() -> None:
    for status in ("idle", "loading", "paused", "ended"):
        quiet = State().put(replace(DECK, status=status))
        for now, before in ((PLAYING, quiet), (quiet, PLAYING)):
            assert silent_midway(heard(1, now, 20.0), heard(0, before, 20.0)) is None
    closing = PLAYING.put(WindowState(closing=True))
    end = heard(0, PLAYING, 157.5)
    assert silent_midway(heard(1, closing, 157.5), end) is None
    assert silent_midway(heard(1, PLAYING, 0.5), end) is None


def test_a_sound_that_stopped_as_a_whole_is_not_silent_midway() -> None:
    stopped = heard(1, PLAYING, 20.0)
    assert silent_midway(stopped._replace(at=2.0), stopped) is None
