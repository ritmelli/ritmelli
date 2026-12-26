from io import BytesIO
from itertools import cycle
from unittest.mock import Mock

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.health.episode_test import look
from ritmelli.health.rule import Look, Rule, Wrong, rules
from ritmelli.health.rules.gave_up import gave_up, queue_stopped
from ritmelli.health.rules.gave_up_test import ALONE, QUEUED, failed
from ritmelli.health.watch import Watch
from ritmelli.kernel import State
from ritmelli.ports.ffmpeg.run import FfmpegDecoder
from ritmelli.ports.process.child import Child
from ritmelli.sources.standby_told_test import BOT, OFFLINE, PRIVATE

BOTH = (gave_up, queue_stopped)
OTHER, SECOND, THIRD = (
    State().put(PlaybackState(Track(f"youtube:{title}", title), "loading"))
    for title in ("Microfone Secreto (USB)", "busca secreta", "Nome Secreto")
)
LOST = (187, 152, 145, 251, -9, None, 1, 4294967291)
REFUSED = (8, 3436169992, 2812791304)


def of_another_file(now: Look, _before: Look, /) -> Wrong:
    return Wrong(now.at, {})


def opened(recorded: Told, *failures: State) -> list[bool]:
    """Whether each failure is worth a report, with 3 as the `opens` of both rules. The
    look before the first one has another song, and no look has the one that fails."""
    recorded.clear()
    both = [each._replace(opens=3) for each in rules if each.check in BOTH]
    watch = Watch([Rule("deck.odd", 0.0, of_another_file, 0), *both])
    for at, state in enumerate((OTHER, *failures)):
        watch.see(look(at, state))
    assert "secret" not in repr(recorded).lower()
    return [each["opens"] for each in recorded if each["code"] != "deck.odd"]


def exit_text(code: int | None, /) -> str:
    ended = Mock(stdout=BytesIO())
    ended.poll.return_value = code
    with pytest.raises(RuntimeError) as raised:
        FfmpegDecoder(Child(ended)).read(1)
    return str(raised.value)


def test_the_third_failure_is_worth_a_report_and_one_with_no_internet_does_not_count(
    recorded: Told,
) -> None:
    ten, three = [OFFLINE[0]] * 10, [OFFLINE[0]] * 3
    details = [*ten, BOT, BOT, *three, BOT, BOT]
    states = map(failed, cycle((ALONE, QUEUED)), details)
    assert opened(recorded, *states) == [*[False] * 15, True, True]


def test_a_video_that_does_not_play_counts_once_for_each_song(recorded: Told) -> None:
    songs = (ALONE, QUEUED, ALONE, SECOND, QUEUED, THIRD, ALONE)
    states = map(failed, songs, cycle((PRIVATE, "Video unavailable")))
    assert opened(recorded, *states) == [*[False] * 5, True, False]


def test_audio_that_does_not_arrive_counts_only_when_a_server_refused_it(
    recorded: Told,
) -> None:
    states = [failed(ALONE, exit_text(code)) for code in (*LOST, *REFUSED)]
    assert opened(recorded, *states) == [*[False] * 10, True]
    told = [each["numbers"] for each in recorded if each["code"] != "deck.odd"]
    assert told == [{"queued": 0, "offline": False}] * 11
