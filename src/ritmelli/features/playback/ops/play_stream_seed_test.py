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
    for query in ("", "?rv=bbbbbbbbbbb"):
        link = f"https://www.youtube.com/live/aaaaaaaaaaa{query}"
        entry = Entry("q1", f"youtube:{link}", link, video="aaaaaaaaaaa")
        taken = advance(State().put(QueueState((entry,), next_qid=2)))
        assert taken
        loading, _, resolve = taken
        assert isinstance(resolve, Resolve)
        found = Resolved(resolve, "memory:one", "aaaaaaaaaaa", title="Song Title")
        loaded = play_stream(loading, found).state
        track = loaded[PlaybackState].track
        assert track and track.title == "Song Title"
        listed = loaded.put(replace(loaded[AutoplayState], found=(CAND,)))
        first = order_by_tempo(listed).state[QueueState].items[0]
        assert first.seed_title == "Song Title"
