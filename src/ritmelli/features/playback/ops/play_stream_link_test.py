from dataclasses import replace

import pytest

from ritmelli.audio.effects import LoadDeck
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import LibraryState, Record, VideoLoudness
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.near_end import STREAM_DROPPED
from ritmelli.features.queue.state import ChannelWanted, Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved

LINK = "youtube:https://soundcloud.com/artist/track"
SAVED = Record(
    "1234567890", "Three", None, "1234567890", None, None, "2000-01-01", lufs=-6.0
)
HEARD = (VideoLoudness(LINK, -14.3),)


@pytest.mark.parametrize(
    ("library", "lufs"),
    [
        (LibraryState(shelf=(SAVED,), loudness=HEARD), -6.0),
        (LibraryState(loudness=HEARD), -14.3),
    ],
)
def test_a_link_of_another_site_loads_with_the_loudness_of_its_record_or_of_its_link(
    library: LibraryState, lufs: float
) -> None:
    deck = PlaybackState(Track(LINK, "Three"), "loading")
    state = State().put(library).put(deck)
    found = Resolved(Resolve(LINK, lane="deck.load"), "https://e.com/3", "1234567890")
    tag = "youtube:1234567890"
    load_deck = LoadDeck(found.stream, 0.0, False, lufs, tag, lane="deck.load")
    told = state.put(replace(deck, load_sent=True))
    assert play_stream(state, found) == Outcome(told, reply_on=load_deck)


@pytest.mark.parametrize(
    ("ref", "channel", "wanted"),
    [(LINK, "Artist", ()), ("youtube:abcdefghijk", None, (ChannelWanted(),))],
)
def test_a_pasted_link_plays_with_the_title_and_length_of_its_stream_and_its_channel(
    ref: str, channel: str | None, wanted: tuple[ChannelWanted, ...]
) -> None:
    state = State().put(PlaybackState(Track(ref, ref.partition(":")[2]), "loading"))
    found = Resolved(Resolve(ref), "https://e.com/3", None, 213.0, "Three", channel)
    told = PlaybackState(Track(ref, "Three", 213.0, channel), "loading", load_sent=True)
    load_deck = LoadDeck(found.stream, 0.0, False, None, lane="deck.load")
    load_deck = replace(load_deck, retry_before=213.0 - STREAM_DROPPED)
    assert play_stream(state, found) == Outcome(
        state.put(told), events=wanted, reply_on=load_deck
    )


def test_a_live_link_drops_the_similar_entries_once_its_stream_gives_its_id() -> None:
    link = "https://www.youtube.com/live/abcdefghijk?si=deck"
    tail = (Entry("q1", "youtube:similar0001", "Similar", 200.0, similar=True),)
    start = State().put(QueueState(items=tail))
    other = start.put(AutoplayState(counted="youtube:before00001"))
    again = start.put(AutoplayState(counted="youtube:abcdefghijk"))
    deck = Track(f"youtube:{link}", "Live", video=link)
    pasted = PlaybackState(deck, "loading")
    back = PlaybackState(replace(deck, video="abcdefghijk"), "loading")
    found = Resolved(Resolve(deck.ref), "https://e.com/4", "abcdefghijk")
    told = play_stream(other.put(pasted), found)
    events = (ChannelWanted(), NextChanged())
    assert (told.state[QueueState].items, told.events) == ((), events)
    kept = [play_stream(each, found) for each in (other.put(back), again.put(pasted))]
    assert [each.state[QueueState].items for each in kept] == [tail, tail]


def test_a_resolved_title_names_the_chosen_seed_and_drops_its_other_video() -> None:
    ref, raw = "youtube:abcdefghijk", Track("youtube:abcdefghijk", "abcdefghijk")
    found = Resolved(Resolve(ref), "https://e.com/3", None, 213.0, "Three", "Vale")
    clip = Entry("q1", "youtube:similar0001", "Vale - Three (Clip)", similar=True)
    start = State().put(QueueState(items=(clip,)))
    seed = AutoplayState(found_of=ref, seed_title="Old")
    other = replace(seed, found_of="youtube:other000001")
    same, sim = Track(ref, "Three"), replace(raw, similar=True)
    cases = ((seed, raw), (seed, same), (seed, sim), (other, raw))
    states = [start.put(a).put(PlaybackState(t, "loading")) for a, t in cases]
    told = [play_stream(each, found).state for each in states]
    got = [(s[AutoplayState].seed_title, s[QueueState].items) for s in told]
    assert got == [*[("Three", ())] * 2, *[("Old", (clip,))] * 2]
