from dataclasses import replace

from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.on_album_track_found_test import (
    ASKED,
    COVER,
    VIDEO,
    found,
)
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def test_the_album_track_found_for_the_cover_of_a_song_leaves_the_song() -> None:
    queue = QueueState(items=(replace(VIDEO, kind="song"),))
    event = replace(found(COVER), of=replace(ASKED, tag="cover"))
    after = swap_for_album_track(State().put(queue), event).state
    assert after[QueueState] == queue
