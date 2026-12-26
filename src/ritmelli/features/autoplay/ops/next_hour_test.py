from ritmelli.features.autoplay.ops.next_hour import left_to_add, next_hour
from ritmelli.features.autoplay.ops.swap_test import CASED, CLIP, HEAD, SAVED
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import Hit, Similar

CAND = Similar(Hit("youtube:cand0000001", "Cand", 200.0, "Artist", None), "song")


def test_a_similar_entry_gets_the_seed_title_from_autoplay_state() -> None:
    seeded = State().put(AutoplayState(found=(CAND,), seed_title="Song A"))
    unseeded = State().put(AutoplayState(found=(CAND,)))
    assert [left_to_add(each)[0].seed_title for each in (seeded, unseeded)] == [
        "Song A",
        None,
    ]


def test_a_saved_song_keeps_its_place_in_the_list() -> None:
    rows = ((CASED.ref, "Cased"), (CLIP, "Clip"))
    clips = (Similar(Hit(*row, 200.0, None, None), "video") for row in rows)
    first = Entry("q2", CAND.hit.ref, "Cand", 200.0, "Artist", similar=True)
    queue = (HEAD, first, CASED)
    state = SAVED.put(QueueState(items=queue))
    listed = state.put(AutoplayState(found=(CAND, *clips)))
    assert next_hour(listed, queue, 5) == [first, CASED, HEAD]
