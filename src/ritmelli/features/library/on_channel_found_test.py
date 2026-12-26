from dataclasses import replace

from ritmelli.features.library.on_channel_found import channel_found
from ritmelli.features.library.on_download_failed_test import RUNNING
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.spread_tempo_test import EMPTY, PLAN
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.sources.effects import ChannelFound, FindChannel
from ritmelli.storage.effects import SaveShelf

VIDEO = "aaaaaaaaaaa"
LINK = f"https://www.youtube.com/live/{VIDEO}"
ADDED = "2000-01-01T00:00:00"
OLD = Record(
    "r1", "Mine", 200.0, VIDEO, None, "Tide", ADDED, plays=3, cover_looked_up=True
)
SURE = replace(OLD, from_youtube=True)
OTHERS = (
    replace(OLD, id="r2", channel="Vale"),
    replace(OLD, id="r3", youtube_id="bbbbbbbbbbb"),
    replace(OLD, id="r4", channel="tide"),
    replace(OLD, id="r6", youtube_id="aaaaaaaaaaA"),
)
LIBRARY = LibraryState(
    downloads=(RUNNING,), listen_ref="shelf:r3", channels_asked=(f"youtube:{VIDEO}",)
)
TRACK = Track("shelf:r1", "Mine", channel="Tide", video=LINK)
ENTRY = Entry("q1", "shelf:r1", "Mine", channel="Tide")
NOT_THE_RECORD = (
    Entry("q2", f"youtube:{VIDEO}", "Mine", channel="Tide"),
    Entry("q3", f"youtube:{LINK}", "Mine", channel="Tide", video=VIDEO),
    Entry("q4", "shelf:r2", "Mine", channel="Vale"),
)


def _answered(state: State, channel: str | None) -> Outcome[Result]:
    return channel_found(state, ChannelFound(FindChannel(f"youtube:{VIDEO}"), channel))


def _playing(shelf: tuple[Record, ...], track: Track, entry: Entry) -> State:
    queue = QueueState((entry, *NOT_THE_RECORD), (Track("shelf:r3", "Mine"), track))
    armed = TransitionState(stage="armed", armed=Armed(entry, PLAN))
    library = EMPTY.put(replace(LIBRARY, shelf=shelf))
    return library.put(PlaybackState(track, "playing")).put(queue).put(armed)


def test_the_right_channel_makes_the_record_and_each_copy_of_it_sure() -> None:
    again = replace(OLD, id="r5", title="Mine again")
    shelf = (*OTHERS, SURE, replace(again, from_youtube=True))
    track = replace(TRACK, video=VIDEO, from_youtube=True)
    entry = replace(ENTRY, video=VIDEO, from_youtube=True)
    start = _playing((*OTHERS, OLD, again), TRACK, ENTRY)
    assert _answered(start, "TIDE - Topic") == Outcome(
        _playing(shelf, track, entry), effects=(SaveShelf(shelf),)
    )


def test_only_capitals_spaces_at_the_ends_and_a_topic_at_the_end_are_left_out() -> None:
    same = (("TIDE", "Tide "), (" Tide - Topic ", "tide"), ("Tide", "Tide  - topic"))
    names = (("Tide", "Tide Band"), ("Straße", "STRASSE"), ("Émile", "Emile"))
    marks = (("Tide", "Ti de"), ("Tide Topic", "Tide"), ("Tide- Topic", "Tide"))
    topics = (("Topic - Tide", "Tide"), ("Tide - Topic - Topic", "Tide"))
    blank = ((" - Topic", " - Topic"), (" - Topic", ""), (" - Topic", None))
    other = (*names, *marks, *topics, *blank, ("Tide", ""), ("Tide", None))
    told = [
        _answered(State().put(LibraryState((replace(OLD, channel=mine),))), found)
        for mine, found in (*same, *other)
    ]
    saved = [bool(each.effects) for each in told]
    assert saved == [True] * len(same) + [False] * len(other)


def test_a_record_deleted_or_replaced_since_the_question_stays_as_it_is() -> None:
    since = ((), OTHERS, (replace(OLD, youtube_id=f"{VIDEO}~9af717e1"),), (SURE,))
    for shelf in since:
        start = _playing(shelf, TRACK, ENTRY)
        assert _answered(start, "Tide") == Outcome(start)


def test_a_deck_that_still_plays_a_deleted_file_is_not_sure_by_the_new_record() -> None:
    for channel, busy in (("nas", False), (None, True)):
        private = replace(TRACK, channel=channel, video=VIDEO)
        library = LibraryState((OLD,), youtube_down=busy)
        deck = PlaybackState(private, "loading" if busy else "playing", starting=busy)
        start = EMPTY.put(library).put(deck)
        done = _answered(start, "Tide")
        assert done.effects == (SaveShelf((SURE,)),)
        assert done.state[PlaybackState] == start[PlaybackState]


def test_a_private_file_whose_id_starts_as_the_one_of_the_video_is_not_sure() -> None:
    video, longer, channel = "aBcDeFgHiJk", "aBcDeFgHiJk~9af717e1", "Tide - Topic"
    plain = replace(OLD, channel=channel, cover_looked_up=False)
    old = replace(plain, id=video, youtube_id=video)
    private = replace(old, id=longer, youtube_id=longer)
    track = replace(TRACK, ref=f"shelf:{video}", channel=channel, similar=True)
    entry = replace(ENTRY, ref=f"shelf:{longer}", channel=channel)
    shelf = (private, replace(old, from_youtube=True))
    sure = replace(track, video=video, from_youtube=True)
    answer = ChannelFound(FindChannel(f"youtube:{video}"), "Tide")
    assert channel_found(_playing((private, old), track, entry), answer) == Outcome(
        _playing(shelf, sure, entry), effects=(SaveShelf(shelf),)
    )
