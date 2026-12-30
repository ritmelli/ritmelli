from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import MOVED
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolve_failed_again_test import LOOKUP, REFUSED
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State

VIDEO = "abcdefghijk"
LINK = "https://a.example/one"
ITEMS = tuple(
    Entry(f"q{n}", f"youtube:similar000{n}", "", similar=True) for n in range(4)
)
START = State().put(QueueState(items=ITEMS))
LINKED = Track(f"youtube:{LINK}", "One", video=LINK)
STREAM = replace(LINKED, video=VIDEO)
COPY = Track(f"shelf:{VIDEO}", "One", video=LINK)
NUMBERED = replace(COPY, ref="shelf:1234567890")
OTHER = Track("youtube:abcdefghijK", "Two", video="abcdefghijK")


def _refused(state: State, track: Track) -> State:
    playing = PlaybackState(track, "playing")
    changed = deck_changed(state.put(playing), MOVED).state
    first = changed[QueueState].items[0]
    finding = replace(changed[TransitionState], stage="finding", qid=first.qid)
    failed = replace(REFUSED, of=replace(LOOKUP, ref=first.ref))
    return resolve_failed(changed.put(finding), failed).state


def _left_after(before: Track, after: Track) -> tuple[Entry, ...]:
    two_left = _refused(_refused(START, before), before)
    again = PlaybackState(LINKED, "loading", starting=True)
    loading = deck_changed(two_left.put(again), MOVED).state
    return _refused(loading, after)[QueueState].items


def test_a_third_song_stays_while_the_same_song_plays_under_another_name() -> None:
    for before, after in (
        (STREAM, STREAM),
        (STREAM, COPY),
        (LINKED, NUMBERED),
        (NUMBERED, LINKED),
    ):
        assert _left_after(before, after) == ITEMS[2:]


def test_another_song_starts_the_count_over() -> None:
    assert _left_after(STREAM, OTHER) == ITEMS[3:]
