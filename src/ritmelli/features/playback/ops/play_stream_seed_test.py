from dataclasses import replace

from ritmelli.features.autoplay.ops.next_hour_test import CAND
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.advance import advance
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import Resolve, Resolved


def test_the_first_suggestion_gets_the_stream_title_of_a_queued_live_link() -> None:
    off = State().put(AutoplayState(on=False))
    for query in ("", "?rv=bbbbbbbbbbb"):
        link = f"https://www.youtube.com/live/aaaaaaaaaaa{query}"
        entry = Entry("q1", f"youtube:{link}", link, video="aaaaaaaaaaa")
        taken = advance(off.put(QueueState((entry,), next_qid=2)))
        assert taken
        loading, _, resolve = taken
        assert isinstance(resolve, Resolve)
        found = Resolved(resolve, "memory:one", "aaaaaaaaaaa", title="Song Title")
        on = loading.put(replace(loading[AutoplayState], on=True, found=(CAND,)))
        early = order_by_tempo(on).state[QueueState]
        other = Entry("q3", "mock:other", "Other", similar=True, pinned=True)
        chosen = Entry("q4", "mock:chosen", "Chosen", seed_title=link)
        mixed = replace(early, items=(*early.items, other, chosen))
        ready = play_stream(on.put(mixed), found).state
        assert ready[QueueState].items[1:] == (other, chosen)
        for state in (ready, order_by_tempo(play_stream(on, found).state).state):
            track = state[PlaybackState].track
            assert track and track.title == "Song Title"
            assert state[QueueState].items[0].seed_title == "Song Title"
