from dataclasses import replace

import pytest

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_channel_found import channel_found
from ritmelli.features.queue.on_channel_wanted import channel_wanted
from ritmelli.features.queue.on_waited import waited
from ritmelli.features.queue.state import ChannelWanted, Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Event, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import ChannelFound, FindChannel

VIDEO = "youtube:abcdefghijk"
NEXT = "youtube:bcdefghijkl"
LIVE = Entry(
    "q2", "youtube:https://www.youtube.com/live/bcdefghijkl", "Two", video="bcdefghijkl"
)
ON_AIR = Track(
    "youtube:https://www.youtube.com/live/abcdefghijk", "One", video="abcdefghijk"
)
CLIP = Entry("q3", "youtube:cdefghijklm", "Vale - One (Clip)", similar=True)
WAIT = Wait(3.0, lane="queue.channel")
MOCK = Entry("q1", "mock:two", "Two")


@pytest.mark.parametrize(
    ("deck", "first", "asked"),
    [
        (Track(VIDEO, "One", channel="Kept"), LIVE, (NEXT,)),
        (Track(VIDEO, "One"), Entry("q1", VIDEO, "One"), (VIDEO,)),
        (Track(VIDEO, "One"), MOCK, (VIDEO,)),
        (None, MOCK, ()),
    ],
)
def test_3_s_after_a_track_wants_its_channel_the_deck_and_the_next_ask_theirs(
    deck: Track | None, first: Entry, asked: tuple[str, ...]
) -> None:
    after = Entry("q2", "youtube:cdefghijklm", "Three")
    queue = QueueState(items=(first, after))
    state = State().put(PlaybackState(deck, "playing")).put(queue)
    assert channel_wanted(state, ChannelWanted()).effects == (WAIT,)
    found = waited(state, Waited(WAIT, "2026-01-01T00:00:00+00:00")).effects
    assert found == tuple(map(FindChannel, asked))


@pytest.mark.parametrize(
    ("deck", "left"),
    [(ON_AIR, []), (None, [None])],
)
def test_a_channel_found_names_its_tracks_and_drops_a_similar_copy_of_the_deck(
    deck: Track | None, left: list[None]
) -> None:
    items, events = (CLIP, Entry("q1", VIDEO, "One"), LIVE), list[Event]()
    state = State().put(PlaybackState(deck, "playing")).put(QueueState(items=items))
    for ref, channel in ((NEXT, "Tide"), (VIDEO, "Vale"), (VIDEO, "Other")):
        done = channel_found(state, ChannelFound(FindChannel(ref), channel))
        state, events = done.state, [*events, *done.events]
    assert state[PlaybackState].track == (deck and replace(deck, channel="Vale"))
    shown = [each.channel for each in state[QueueState].items]
    assert shown == [*left, "Vale", "Tide"]
    assert events == ([] if left else [NextChanged()])
    assert state[AutoplayState].left_out_songs == (() if left else ("one vale",))
