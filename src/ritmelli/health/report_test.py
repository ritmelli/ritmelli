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
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.health.episode_test import look
from ritmelli.health.rule import Look, Rule, Wrong, rules
from ritmelli.health.rules.ended_early_test import TWO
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


def asked(title: str, queue: tuple[Entry, ...] = (), /) -> State:
    deck = PlaybackState(Track(f"youtube:{title}", title), "loading")
    return State().put(deck).put(QueueState(queue))


BOTH = (gave_up, queue_stopped)
OTHER = asked("Microfone Secreto (USB)")
SECOND = asked("busca secreta")
THIRD = asked("Nome Secreto")
MEMBERS = (
    "Join this channel to get access to members-only content like this video, and other"
    " exclusive perks."
)
BROKEN = "Unable to extract initial player response"
NO_ADDRESS = "YouTube didn't give an audio address"
LIMITED = "dQw4w9WgXcQ: This content isn't available, try again later."
LOST = (0, 187, 152, 145, 251, -9, None, 1, 4294967291)
REFUSED = (8, 3436169992, 2812791304, 3419392776, 3335375624)
KEPT = State().put(replace(DECK, track=replace(TRACK, ref="shelf:dQw4w9WgXcQ")))
SAVED = replace(SAVE, status="done", record_id="dQw4w9WgXcQ")
SAVED_AS_IT_PLAYS = KEPT.put(LibraryState(downloads=(SAVED,)))
ANOTHER_SAVES = KEPT.put(LibraryState(downloads=(replace(SAVE, id="youtube:other"),)))
UNKNOWN = State().put(replace(DECK, track=None))
SILENCE = (*[20.0] * 8, *map(float, range(62)))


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


def test_a_refused_pc_counts_each_time_and_no_internet_never(recorded: Told) -> None:
    ten, three = [OFFLINE[0]] * 10, [OFFLINE[0]] * 3
    for said in (BOT, "Too many requests", f"dQw4w9WgXcQ: {BOT}", LIMITED):
        details = [*ten, said, said, *three, said, said]
        states = map(failed, cycle((ALONE, QUEUED)), details)
        assert opened(recorded, *states) == [*[False] * 15, True, True]


def test_any_other_failure_counts_once_for_each_song(recorded: Told) -> None:
    songs = (ALONE, QUEUED, ALONE, SECOND, QUEUED, THIRD, ALONE)
    only_the_third_song = [*[False] * 5, True, False]
    for said in ((PRIVATE, "Video unavailable"), (MEMBERS,), (BROKEN,)):
        states = map(failed, songs, cycle(said))
        assert opened(recorded, *states) == only_the_third_song
    gone = [play_failed(each, "queue.audio_missing").state for each in songs]
    assert opened(recorded, *gone) == only_the_third_song


def test_a_video_is_the_same_by_any_link_and_not_by_its_title(recorded: Told) -> None:
    links = (ALONE, SECOND, THIRD, ALONE, ALONE)
    videos = [*["dQw4w9WgXcQ"] * 2, *["b-4290c1429"] * 2, "aaaaaaaaaaa"]
    for said in (PRIVATE, MEMBERS, BROKEN):
        states = map(failed, links, [f"{each}: {said}" for each in videos])
        assert opened(recorded, *states) == [*[False] * 4, True]
    close = ("dQw4w9WgXcQ", "DQw4w9WgXcQ", "dQw4w9WgXcq", "dQw4w9WgXcQ")
    told = [failed(ALONE, f"{each}: {BROKEN}") for each in close]
    pasted = [failed(asked(f"https://youtu.be/{each}"), NO_ADDRESS) for each in close]
    for states in (told, pasted):
        assert opened(recorded, *states) == [False, False, True, False]
    sites = ("youtu.be/", "m.youtube.com/watch?v=", "https://youtube.com/watch?v=")
    by_link = [failed(asked(f"{each}{close[0]}"), NO_ADDRESS) for each in sites]
    with_and_with_no_id = (f"dQw4w9WgXcQ: {BROKEN}", text_of(8))
    one = [failed(ALONE, said) for said in with_and_with_no_id * 3]
    numbered = [failed(ALONE, "abc-429-xyQ: Private video") for _ in range(3)]
    for states in ([told[1], told[0], *by_link], one, numbered):
        assert opened(recorded, *states) == [False] * len(states)


def test_lost_audio_counts_once_a_song_when_a_server_refused_it(recorded: Told) -> None:
    codes = (*LOST, 8, *REFUSED)
    songs = map(asked, [f"Nome Secreto {each}" for each in codes], cycle(((), TWO)))
    states = map(failed, songs, map(text_of, codes))
    assert opened(recorded, *states) == [*[False] * 12, True, True, True]
    told = [each["numbers"] for each in recorded if each["code"] != "deck.odd"]
    assert not any(each["offline"] for each in told)


def lines(recorded: Told, opens: int, /, *seen: tuple[State, float]) -> list[bool]:
    """Whether each line is worth a report, with one watch for the rules of two files
    and `opens` in all of them."""
    recorded.clear()
    both = [each for each in rules if each.check in (*BOTH, silent_midway)]
    watch = Watch([each._replace(opens=opens) for each in both])
    for at, (state, second) in enumerate(seen):
        watch.see(heard(at, state, second))
    return [each["opens"] for each in recorded]


def test_a_silence_is_counted_apart_and_opens_at_once_in_a_file(recorded: Told) -> None:
    silence = [(PLAYING, second) for second in SILENCE]
    failures = [(failed(ALONE, BOT), 0.0) for _ in range(3)]
    seen = [*silence, *silence, failures[0], *silence, *failures[1:]]
    assert lines(recorded, 3, *seen) == [*[False] * 5, True, False, False, True]
    songs = (PLAYING, SAVED_AS_IT_PLAYS, KEPT, ANOTHER_SAVES, UNKNOWN, PLAYING)
    seen = [(state, second) for state in songs for second in SILENCE]
    for opens, marked in (4, [False, False, True, True, False, True]), (0, [False] * 6):
        ends = lines(recorded, opens, *seen)
        assert ends == [each for first in marked for each in (first, False)]
