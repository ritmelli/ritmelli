from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.on_deck_failed_test import MOVED
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.ops.keep_trying import keep_trying
from ritmelli.features.queue.ops.keep_trying_test import AGAIN, DOWN, SIMILAR, WAITS
from ritmelli.features.queue.ops.no_retries import ends_internet_wait
from ritmelli.features.queue.ops.stream_failed_test import DROPPED, LOADING, VIDEO
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, State

HISTORY = tuple(Track(f"mock:{n}", "Old") for n in range(50))
PLAYED = tuple(f"youtube:{n:011d}" for n in range(2000))
FULL = QueueState((SIMILAR,), HISTORY, played=PLAYED)
START = State().put(AutoplayState()).put(LOADING)


def test_full_lists_lose_their_oldest_only_when_the_recommendation_stays() -> None:
    dropped = START.put(replace(FULL, retrying=VIDEO, retries=1))
    tried = keep_trying(dropped, DOWN)
    assert tried is not None
    waits = START.put(replace(FULL, waiting=WAITS))
    back = keep_trying(tried.state, DOWN)
    assert back == Outcome(waits, effects=AGAIN, events=MOVED)
    for stays in (tried.state, forget(tried.state, SIMILAR.ref)):
        left = ends_internet_wait(stays)[QueueState]
        assert left.history == (*HISTORY[1:], DROPPED)
        assert left.played == (*PLAYED[1:], VIDEO)
