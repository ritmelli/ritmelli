from dataclasses import replace

from ritmelli.features.autoplay.ops.next_hour_test import CAND
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.went_ahead import went_ahead
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import State
from ritmelli.sources.effects import Resolve, Resolved


def test_the_first_suggestion_gets_the_stream_title_of_a_queued_live_link() -> None:
    off = State().put(AutoplayState(on=False))
    for query, refill in (("", None), ("?rv=bbbbbbbbbbb", "youtube:zzzzzzzzzzz")):
        link = f"https://www.youtube.com/live/aaaaaaaaaaa{query}"
        entry = Entry("q1", f"youtube:{link}", link, video="aaaaaaaaaaa")
        taken = went_ahead(off.put(QueueState((entry,), next_qid=2)))
        assert taken and isinstance(taken.reply_on, Resolve)
        loading, resolve = taken.state, taken.reply_on
        found = Resolved(resolve, "memory:a", entry.video, 180, "Song Title", "Artist")
        copy = replace(CAND, hit=replace(CAND.hit, title="Song Title"))
        hit = replace(CAND.hit, ref="youtube:ccccccccccc", title="Other Track")
        tracks = (copy, replace(CAND, hit=hit))
        seed = replace(loading[AutoplayState], on=True, found=tracks)
        if refill:
            seed = replace(seed, last_similar=refill, found_of=refill)
        on = loading.put(seed)
        early = order_by_tempo(on).state[QueueState]
        assert [e.title for e in early.items] == ["Song Title", "Other Track"]
        other = Entry("q4", "mock:other", "Song Title", similar=True, pinned=True)
        chosen = Entry("q5", "mock:chosen", "Song Title")
        mixed = replace(early, items=(*early.items, other, chosen))
        ready = play_stream(on.put(mixed), found).state
        assert ready[PlaybackState].backup == ()
        skip = went_ahead(ready)
        assert skip and skip.reply_on == Resolve(
            hit.ref, similar=True, lane="deck.load"
        )
        assert ready[QueueState].items[1:] == (other, chosen)
        for state in (ready, order_by_tempo(play_stream(on, found).state).state):
            track = state[PlaybackState].track
            assert track and track.title == "Song Title"
            assert state[QueueState].items[0].seed_title == "Song Title"


def test_the_stream_channel_alone_can_identify_a_second_video_of_the_song() -> None:
    track = Track("youtube:aaaaaaaaaaa", "Song Title")
    title = "Artist - Song Title (Official Video)"
    clip = Entry("q1", CAND.hit.ref, title, similar=True)
    start = State().put(PlaybackState(track, "loading")).put(QueueState((clip,)))
    stream = Resolved(Resolve(track.ref), "memory:a", channel="Artist")
    ready = play_stream(start, stream)
    assert ready.state[QueueState].items == ()
    assert ready.events == (NextChanged(),)
