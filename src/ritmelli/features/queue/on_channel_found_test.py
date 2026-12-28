from dataclasses import replace

import pytest

from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_channel_found import channel_found
from ritmelli.features.queue.on_channel_wanted import channel_wanted
from ritmelli.features.queue.on_waited import waited
from ritmelli.features.queue.state import ChannelWanted, Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import State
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
    ("deck", "shown"),
    [(ON_AIR, replace(ON_AIR, channel="Vale")), (None, None)],
)
def test_a_channel_found_names_the_tracks_of_its_video_that_have_none(
    deck: Track | None, shown: Track | None
) -> None:
    items = (Entry("q1", VIDEO, "One"), LIVE)
    state = State().put(PlaybackState(deck, "playing")).put(QueueState(items=items))
    for ref, channel in ((NEXT, "Tide"), (VIDEO, "Vale"), (VIDEO, "Other")):
        state = channel_found(state, ChannelFound(FindChannel(ref), channel)).state
    assert state[PlaybackState].track == shown
    assert [each.channel for each in state[QueueState].items] == ["Vale", "Tide"]
    clip = Entry("q1", NEXT, "Artist - Song Title (Official Video)", similar=True)
    playing = PlaybackState(replace(ON_AIR, title="Song Title"), "playing")
    other = Entry("q2", "mock:other", "Other Track", similar=True)
    items = (clip, other, replace(clip, qid="q3", pinned=True))
    queue = QueueState(items, shuffle=True, built_order=("q3", "q1", "q2"))
    state = State().put(playing).put(queue)
    heard = channel_found(state, ChannelFound(FindChannel(VIDEO), "Artist"))
    assert heard.events == (NextChanged(),)
    assert heard.state[QueueState] == replace(
        queue, items=items[1:], built_order=("q3", "q2")
    )
