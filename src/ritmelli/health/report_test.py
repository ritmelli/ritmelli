from dataclasses import replace
from io import BytesIO
from itertools import cycle
from unittest.mock import Mock

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.feeder import Feed, Feeder
from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.health.episode_test import look
from ritmelli.health.rule import Look, Rule, Wrong, rules
from ritmelli.health.rules.gave_up import gave_up, queue_stopped
from ritmelli.health.rules.gave_up_test import ALONE, QUEUED, failed
from ritmelli.health.rules.silent_midway import silent_midway
from ritmelli.health.rules.stuck_loading_test import SAVE, TRACK
from ritmelli.health.watch import Watch
from ritmelli.health.wrong_on_deck_test import DECK, PLAYING, heard
from ritmelli.kernel import State
from ritmelli.ports.ffmpeg.run import FfmpegDecoder
from ritmelli.ports.process.child import Child
from ritmelli.sources.standby_told_test import BOT, OFFLINE, PRIVATE

BOTH = (gave_up, queue_stopped)
OTHER, SECOND, THIRD = (
    State().put(PlaybackState(Track(f"youtube:{title}", title), "loading"))
    for title in ("Microfone Secreto (USB)", "busca secreta", "Nome Secreto")
)
LOST = (0, 187, 152, 145, 251, -9, None, 1, 4294967291)
REFUSED = (8, 3436169992, 2812791304, 3419392776, 3335375624)
KEPT = State().put(replace(DECK, track=replace(TRACK, ref="shelf:dQw4w9WgXcQ")))
SAVED = replace(SAVE, status="done", record_id="dQw4w9WgXcQ")
SAVED_AS_IT_PLAYS = KEPT.put(LibraryState(downloads=(SAVED,)))
UNKNOWN = State().put(replace(DECK, track=None))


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


def text_of(code: int | None, /) -> str:
    """What the deck says of a song with no sound, when ffmpeg leaves this exit code."""
    ended, deck = Mock(stdout=BytesIO()), Deck(1)
    ended.poll.return_value = code
    decoder = Mock(read=FfmpegDecoder(Child(ended)).read)
    deck.switch(1, 0.0)
    feeder = Feeder(deck, Mock(return_value=decoder), 1, 1, {})
    feeder.ask(Feed(1, "a.webm", 0.0, False, False))
    feeder.run(lambda: deck.failed is None)
    return deck.failed or ""


def test_the_third_failure_is_worth_a_report_and_one_with_no_internet_does_not_count(
    recorded: Told,
) -> None:
    ten, three = [OFFLINE[0]] * 10, [OFFLINE[0]] * 3
    details = [*ten, BOT, BOT, *three, BOT, BOT]
    states = map(failed, cycle((ALONE, QUEUED)), details)
    assert opened(recorded, *states) == [*[False] * 15, True, True]


def test_a_video_that_does_not_play_and_a_file_that_is_gone_count_once_for_each_song(
    recorded: Told,
) -> None:
    songs = (ALONE, QUEUED, ALONE, SECOND, QUEUED, THIRD, ALONE)
    states = map(failed, songs, cycle((PRIVATE, "Video unavailable")))
    assert opened(recorded, *states) == [*[False] * 5, True, False]
    gone = [play_failed(each, "queue.audio_missing").state for each in songs]
    assert opened(recorded, *gone) == [*[False] * 5, True, False]


def test_a_video_is_the_same_by_any_link_and_another_by_the_same_title(
    recorded: Told,
) -> None:
    links = (ALONE, SECOND, THIRD, ALONE, ALONE)
    videos = [*["dQw4w9WgXcQ"] * 2, *["b-4290c1429"] * 2, "aaaaaaaaaaa"]
    states = map(failed, links, [f"{each}: {PRIVATE}" for each in videos])
    assert opened(recorded, *states) == [*[False] * 4, True]


def test_audio_that_does_not_arrive_counts_only_when_a_server_refused_it(
    recorded: Told,
) -> None:
    states = map(failed, cycle((ALONE, QUEUED)), map(text_of, (*LOST, *REFUSED)))
    assert opened(recorded, *states) == [*[False] * 11, True, True, True]
    told = [each["numbers"] for each in recorded if each["code"] != "deck.odd"]
    assert not any(each["offline"] for each in told)


def test_a_silence_is_worth_a_report_at_once_in_a_file_and_the_third_time_in_a_stream(
    recorded: Told,
) -> None:
    [found] = [each for each in rules if each.check is silent_midway]
    seconds = [*[20.0] * 8, *map(float, range(62))]
    songs = (SAVED_AS_IT_PLAYS, KEPT, UNKNOWN, PLAYING)
    seen = [(state, second) for state in songs for second in seconds]
    for opens, marked in (3, [False, True, False, True]), (0, [False] * 4):
        recorded.clear()
        watch = Watch([found._replace(opens=opens)])
        for at, (state, second) in enumerate(seen):
            watch.see(heard(at, state, second))
        ends = [each["opens"] for each in recorded]
        assert ends == [each for first in marked for each in (first, False)]
